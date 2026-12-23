/* SPDX-License-Identifier: GPL-3.0-or-later
 *
 * OctaLab Monolithic Self-Contained Launcher (Windows PE & macOS Mach-O)
 *
 * Unpacks the embedded zstd-compressed runtime payload ONCE into an isolated
 * cache directory (%LOCALAPPDATA%\OctaLab\runtime\<key> on Windows,
 * ~/Library/Application Support/OctaLab/runtime/<key> on macOS, or
 * $OCTALAB_RUNTIME_DIR for USB/portable mode) and launches the bundled
 * Python + OctaLab + unmodified GNU Octave + OctaLink + octc directly.
 *
 * Zero external runtime DLLs (compiled with /MT on MSVC, libSystem on macOS).
 */

#define _CRT_SECURE_NO_WARNINGS
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "zstd.h"

#ifdef _WIN32
#  define WIN32_LEAN_AND_MEAN
#  include <windows.h>
#  include <direct.h>
#  include <io.h>
#  include <process.h>
#  define PATH_SEP '\\'
#else
#  include <dirent.h>
#  include <limits.h>
#  include <sys/stat.h>
#  include <sys/types.h>
#  include <unistd.h>
#  ifdef __APPLE__
#    include <mach-o/getsect.h>
#    include <mach-o/loader.h>
/* From <mach-o/ldsyms.h>, which Zig's macOS headers lack. */
extern const struct mach_header_64 _mh_execute_header;
#  endif
#  define PATH_SEP '/'
#endif

#define SFX_MAGIC "OCTALAB_SFX_V01"
#define SFX_MAGIC_LEN 16
#define SFX_FOOTER_SIZE 96

/* Binary footer written at EOF on PE/ELF (little-endian):
 *   0..15  : magic ("OCTALAB_SFX_V01\0")
 *  16..23  : uint64 payload_offset
 *  24..31  : uint64 compressed_size
 *  32..39  : uint64 uncompressed_size
 *  40..71  : char runtime_key[32] (NUL-terminated ASCII, e.g. "0.1.0-a1b2c3d4")
 *  72..95  : reserved (zeroes)
 */

static uint32_t rd_u32(const uint8_t *p) {
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static uint64_t rd_u64(const uint8_t *p) {
    return (uint64_t)rd_u32(p) | ((uint64_t)rd_u32(p + 4) << 32);
}

static void fail_msg(const char *msg) {
    fprintf(stderr, "OctaLab launcher error: %s\n", msg);
#ifdef _WIN32
    if (!GetConsoleWindow()) {
        MessageBoxA(NULL, msg, "OctaLab Launcher Error", MB_OK | MB_ICONERROR);
    }
#endif
}

static int file_exists(const char *path) {
#ifdef _WIN32
    DWORD attr = GetFileAttributesA(path);
    return (attr != INVALID_FILE_ATTRIBUTES);
#else
    struct stat st;
    return (lstat(path, &st) == 0);
#endif
}

static int mkdir_p(const char *path) {
    char tmp[4096];
    size_t len = strlen(path);
    if (len == 0 || len >= sizeof(tmp)) return -1;
    memcpy(tmp, path, len + 1);

    for (size_t i = 1; i < len; ++i) {
        if (tmp[i] == '/' || tmp[i] == '\\') {
#ifdef _WIN32
            if (i == 2 && tmp[1] == ':') continue;
#endif
            char saved = tmp[i];
            tmp[i] = '\0';
#ifdef _WIN32
            _mkdir(tmp);
#else
            mkdir(tmp, 0755);
#endif
            tmp[i] = saved;
        }
    }
#ifdef _WIN32
    _mkdir(tmp);
#else
    mkdir(tmp, 0755);
#endif
    return 0;
}

static int ensure_parent_dir_cached(const char *filepath, char last_dir[4096]) {
    const char *sep = NULL;
    for (const char *p = filepath; *p; ++p) {
        if (*p == '/' || *p == '\\') sep = p;
    }
    if (!sep) return 0;
    size_t dlen = (size_t)(sep - filepath);
    if (dlen >= 4096) return -1;
    if (last_dir[0] && strlen(last_dir) == dlen && memcmp(last_dir, filepath, dlen) == 0) {
        return 0;
    }
    memcpy(last_dir, filepath, dlen);
    last_dir[dlen] = '\0';
    return mkdir_p(last_dir);
}

#ifdef _WIN32
/* Lightweight zero-dependency Win32 first-run unpack progress splash */
typedef struct {
    HWND hwnd;
    int pct;
    int active;
} SplashWin;

static SplashWin g_splash = { NULL, 0, 0 };

static LRESULT CALLBACK splash_wndproc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp) {
    if (msg == WM_PAINT) {
        PAINTSTRUCT ps;
        HDC hdc = BeginPaint(hwnd, &ps);
        RECT rc;
        GetClientRect(hwnd, &rc);

        HBRUSH bg = CreateSolidBrush(RGB(255, 255, 255));
        FillRect(hdc, &rc, bg);
        DeleteObject(bg);

        /* MATLAB-blue top accent bar */
        RECT hdr = { 0, 0, rc.right, 34 };
        HBRUSH blue = CreateSolidBrush(RGB(0, 118, 168));
        FillRect(hdc, &hdr, blue);
        DeleteObject(blue);

        /* Subtle border */
        HBRUSH bdr = CreateSolidBrush(RGB(0, 91, 130));
        FrameRect(hdc, &rc, bdr);
        DeleteObject(bdr);

        SetBkMode(hdc, TRANSPARENT);
        HFONT f_title = CreateFontA(18, 0, 0, 0, FW_SEMIBOLD, 0, 0, 0, DEFAULT_CHARSET,
                                    OUT_DEFAULT_PRECIS, CLIP_DEFAULT_PRECIS, CLEARTYPE_QUALITY,
                                    DEFAULT_PITCH | FF_SWISS, "Segoe UI");
        HFONT f_body = CreateFontA(15, 0, 0, 0, FW_NORMAL, 0, 0, 0, DEFAULT_CHARSET,
                                   OUT_DEFAULT_PRECIS, CLIP_DEFAULT_PRECIS, CLEARTYPE_QUALITY,
                                   DEFAULT_PITCH | FF_SWISS, "Segoe UI");

        HGDIOBJ old_f = SelectObject(hdc, f_title);
        SetTextColor(hdc, RGB(255, 255, 255));
        RECT trc = { 16, 6, rc.right - 16, 30 };
        DrawTextA(hdc, "OctaLab R2025a", -1, &trc, DT_LEFT | DT_VCENTER | DT_SINGLELINE);

        SelectObject(hdc, f_body);
        SetTextColor(hdc, RGB(40, 50, 62));
        char msg_buf[128];
        snprintf(msg_buf, sizeof(msg_buf),
                 "Preparing portable runtime (first launch only)... %d%%", g_splash.pct);
        RECT mrc = { 16, 46, rc.right - 16, 70 };
        DrawTextA(hdc, msg_buf, -1, &mrc, DT_LEFT | DT_VCENTER | DT_SINGLELINE);

        /* Progress track + fill */
        RECT track = { 16, 76, rc.right - 16, 92 };
        HBRUSH trk_br = CreateSolidBrush(RGB(224, 232, 240));
        FillRect(hdc, &track, trk_br);
        DeleteObject(trk_br);

        int pct = g_splash.pct < 0 ? 0 : (g_splash.pct > 100 ? 100 : g_splash.pct);
        int fill_w = (int)((track.right - track.left) * pct / 100);
        if (fill_w > 0) {
            RECT fill = { track.left, track.top, track.left + fill_w, track.bottom };
            HBRUSH fl_br = CreateSolidBrush(RGB(0, 118, 168));
            FillRect(hdc, &fill, fl_br);
            DeleteObject(fl_br);
        }

        SelectObject(hdc, old_f);
        DeleteObject(f_title);
        DeleteObject(f_body);
        EndPaint(hwnd, &ps);
        return 0;
    }
    return DefWindowProcA(hwnd, msg, wp, lp);
}

static void splash_open(int show_ui) {
    if (!show_ui) return;
    WNDCLASSA wc;
    memset(&wc, 0, sizeof(wc));
    wc.lpfnWndProc = splash_wndproc;
    wc.hInstance = GetModuleHandleA(NULL);
    wc.lpszClassName = "OctaLabSplashWnd";
    wc.hCursor = LoadCursorA(NULL, IDC_WAIT);
    RegisterClassA(&wc);

    int w = 440, h = 112;
    int sw = GetSystemMetrics(SM_CXSCREEN);
    int sh = GetSystemMetrics(SM_CYSCREEN);
    int x = (sw > w) ? (sw - w) / 2 : 40;
    int y = (sh > h) ? (sh - h) / 2 : 40;
    g_splash.pct = 0;
    g_splash.hwnd = CreateWindowExA(
        WS_EX_TOPMOST | WS_EX_TOOLWINDOW, "OctaLabSplashWnd", "OctaLab R2025a",
        WS_POPUP | WS_VISIBLE, x, y, w, h, NULL, NULL, wc.hInstance, NULL
    );
    if (g_splash.hwnd) {
        g_splash.active = 1;
        ShowWindow(g_splash.hwnd, SW_SHOWNOACTIVATE);
        UpdateWindow(g_splash.hwnd);
    }
}

static void splash_update(int pct) {
    if (!g_splash.active || !g_splash.hwnd) return;
    if (pct != g_splash.pct) {
        g_splash.pct = pct;
        InvalidateRect(g_splash.hwnd, NULL, FALSE);
        UpdateWindow(g_splash.hwnd);
    }
    MSG msg;
    while (PeekMessageA(&msg, g_splash.hwnd, 0, 0, PM_REMOVE)) {
        TranslateMessage(&msg);
        DispatchMessageA(&msg);
    }
}

static void splash_close(void) {
    if (g_splash.hwnd) {
        DestroyWindow(g_splash.hwnd);
        g_splash.hwnd = NULL;
    }
    g_splash.active = 0;
}
#else
static void splash_open(int show_ui) { (void)show_ui; }
static void splash_update(int pct) { (void)pct; }
static void splash_close(void) {}
#endif

static int is_safe_relpath(const char *rel) {
    if (!rel || rel[0] == '\0' || rel[0] == '/' || rel[0] == '\\') return 0;
#ifdef _WIN32
    if (rel[1] == ':') return 0;
#endif
    const char *p = rel;
    while (*p) {
        if (p[0] == '.' && p[1] == '.' && (p[2] == '\0' || p[2] == '/' || p[2] == '\\')) {
            return 0;
        }
        while (*p && *p != '/' && *p != '\\') ++p;
        while (*p == '/' || *p == '\\') ++p;
    }
    return 1;
}

/* Streaming archive unpacker from zstd-compressed buffer into dest_dir */
typedef struct {
    uint8_t *buf;
    size_t cap;
    size_t len;
    size_t pos;
    ZSTD_DStream *dstream;
    ZSTD_inBuffer zin;
    int eof;
} StreamReader;

static int sr_init(StreamReader *sr, const uint8_t *comp, size_t comp_size) {
    memset(sr, 0, sizeof(*sr));
    sr->dstream = ZSTD_createDStream();
    if (!sr->dstream) return -1;
    if (ZSTD_isError(ZSTD_initDStream(sr->dstream))) return -1;
    sr->cap = ZSTD_DStreamOutSize() * 2;
    if (sr->cap < 262144) sr->cap = 262144;
    sr->buf = (uint8_t *)malloc(sr->cap);
    if (!sr->buf) return -1;
    sr->zin.src = comp;
    sr->zin.size = comp_size;
    sr->zin.pos = 0;
    return 0;
}

static void sr_free(StreamReader *sr) {
    if (sr->dstream) ZSTD_freeDStream(sr->dstream);
    free(sr->buf);
}

static int sr_read_exact(StreamReader *sr, uint8_t *dst, size_t n) {
    size_t got = 0;
    while (got < n) {
        size_t avail = sr->len - sr->pos;
        if (avail > 0) {
            size_t take = (n - got < avail) ? (n - got) : avail;
            if (dst) memcpy(dst + got, sr->buf + sr->pos, take);
            sr->pos += take;
            got += take;
            continue;
        }
        if (sr->eof) return -1;
        sr->pos = 0;
        sr->len = 0;
        ZSTD_outBuffer zout = { sr->buf, sr->cap, 0 };
        size_t ret = ZSTD_decompressStream(sr->dstream, &zout, &sr->zin);
        if (ZSTD_isError(ret)) return -1;
        sr->len = zout.pos;
        if (zout.pos == 0 && sr->zin.pos >= sr->zin.size) {
            sr->eof = 1;
            if (got < n) return -1;
        }
    }
    return 0;
}

static int sr_copy_to_file(StreamReader *sr, FILE *fp, uint64_t n) {
    uint8_t chunk[65536];
    uint64_t rem = n;
    while (rem > 0) {
        size_t want = (rem > sizeof(chunk)) ? sizeof(chunk) : (size_t)rem;
        if (sr_read_exact(sr, chunk, want) != 0) return -1;
        if (fwrite(chunk, 1, want, fp) != want) return -1;
        rem -= want;
    }
    return 0;
}

static int unpack_payload(const uint8_t *comp, size_t comp_size, const char *dest_dir, int show_ui) {
    StreamReader sr;
    if (sr_init(&sr, comp, comp_size) != 0) {
        fail_msg("Failed to initialize zstd decompressor.");
        return -1;
    }
    if (mkdir_p(dest_dir) != 0) {
        sr_free(&sr);
        fail_msg("Failed to create runtime cache directory.");
        return -1;
    }

    splash_open(show_ui);
    char last_dir[4096];
    last_dir[0] = '\0';
    unsigned long file_count = 0;
    int last_pct = -1;

    int rc = 0;
    for (;;) {
        uint8_t etype = 0;
        if (sr_read_exact(&sr, &etype, 1) != 0) { rc = -1; break; }
        if (etype == 0) break; /* clean end-of-archive sentinel */

        uint8_t hdr[16];
        if (sr_read_exact(&sr, hdr, 16) != 0) { rc = -1; break; }
        uint32_t mode = rd_u32(hdr);
        uint32_t plen = rd_u32(hdr + 4);
        uint64_t dlen = rd_u64(hdr + 8);
        if (plen == 0 || plen >= 2048) { rc = -1; break; }

        char rel[2048];
        if (sr_read_exact(&sr, (uint8_t *)rel, plen) != 0) { rc = -1; break; }
        rel[plen] = '\0';
        if (!is_safe_relpath(rel)) { rc = -1; break; }

        char full[4096];
        snprintf(full, sizeof(full), "%s%c%s", dest_dir, PATH_SEP, rel);
#ifdef _WIN32
        for (char *p = full; *p; ++p) if (*p == '/') *p = '\\';
#endif

        if (etype == 'D') {
            mkdir_p(full);
            snprintf(last_dir, sizeof(last_dir), "%s", full);
        } else if (etype == 'F') {
            ensure_parent_dir_cached(full, last_dir);
#ifndef _WIN32
            unlink(full);
#endif
            FILE *fp = fopen(full, "wb");
            if (!fp) {
                fprintf(stderr, "OctaLab unpack fopen failed (%d): %s\n", errno, rel);
                rc = -1;
                break;
            }
            int wrc = sr_copy_to_file(&sr, fp, dlen);
            fclose(fp);
            if (wrc != 0) {
                fprintf(stderr, "OctaLab unpack write failed: %s\n", rel);
                rc = -1;
                break;
            }
#ifndef _WIN32
            if (mode) chmod(full, (mode_t)(mode & 0777));
#else
            (void)mode;
#endif
            if ((++file_count & 127UL) == 0 && comp_size > 0) {
                int pct = (int)((sr.zin.pos * 100ULL) / comp_size);
                if (pct > 99) pct = 99;
                splash_update(pct);
                if (pct != last_pct && (pct % 10 == 0)) {
                    last_pct = pct;
                    fprintf(stderr, "[OctaLab] Preparing portable runtime... %d%%\n", pct);
                    fflush(stderr);
                }
            }
        } else if (etype == 'L') {
            if (dlen >= 2048) { rc = -1; break; }
            char target[2048];
            if (sr_read_exact(&sr, (uint8_t *)target, (size_t)dlen) != 0) { rc = -1; break; }
            target[dlen] = '\0';
            ensure_parent_dir_cached(full, last_dir);
#ifndef _WIN32
            unlink(full);
            if (symlink(target, full) != 0) {
                fprintf(stderr, "OctaLab unpack symlink failed (%d): %s -> %s\n", errno, rel, target);
                rc = -1;
                break;
            }
#else
            (void)target;
#endif
        } else {
            fprintf(stderr, "OctaLab unpack unknown entry type 0x%02x at %s\n", etype, rel);
            rc = -1;
            break;
        }
    }

    splash_update(100);
    splash_close();
    sr_free(&sr);
    if (rc != 0) fail_msg("Corrupted or truncated OctaLab payload.");
    return rc;
}

static void get_runtime_base(char *out, size_t cap) {
    const char *override = getenv("OCTALAB_RUNTIME_DIR");
    if (override && override[0]) {
        snprintf(out, cap, "%s", override);
        return;
    }
#ifdef _WIN32
    const char *local = getenv("LOCALAPPDATA");
    if (local && local[0]) {
        snprintf(out, cap, "%s\\OctaLab\\runtime", local);
        return;
    }
    const char *prof = getenv("USERPROFILE");
    snprintf(out, cap, "%s\\AppData\\Local\\OctaLab\\runtime", prof ? prof : ".");
#elif defined(__APPLE__)
    const char *home = getenv("HOME");
    snprintf(out, cap, "%s/Library/Application Support/OctaLab/runtime", home ? home : "/tmp");
#else
    const char *xdg = getenv("XDG_DATA_HOME");
    if (xdg && xdg[0]) {
        snprintf(out, cap, "%s/octalab/runtime", xdg);
        return;
    }
    const char *home = getenv("HOME");
    snprintf(out, cap, "%s/.local/share/octalab/runtime", home ? home : "/tmp");
#endif
}

/* Locate embedded zstd payload + runtime_key.
 * On macOS: reads __DATA,__octalab_sfx section (header: 32-byte key + zstd stream).
 * On Windows/ELF: reads 96-byte footer at EOF and loads payload slice into memory.
 */
static int load_embedded_payload(
    uint8_t **out_buf,
    size_t *out_size,
    int *out_owned,
    char out_key[33]
) {
    memset(out_key, 0, 33);
#if defined(__APPLE__) && defined(OCTALAB_MACHO_SECTION)
    unsigned long sect_size = 0;
    uint8_t *sect = getsectiondata(&_mh_execute_header, "__DATA", "__octalab_sfx", &sect_size);
    if (!sect || sect_size <= 48) {
        fail_msg("Embedded Mach-O __DATA,__octalab_sfx payload missing.");
        return -1;
    }
    if (memcmp(sect, SFX_MAGIC, 15) != 0) {
        fail_msg("Invalid Mach-O OctaLab SFX magic.");
        return -1;
    }
    memcpy(out_key, sect + 16, 32);
    out_key[32] = '\0';
    *out_buf = sect + 48;
    *out_size = (size_t)(sect_size - 48);
    *out_owned = 0;
    return 0;
#else
    char self_path[4096];
#ifdef _WIN32
    DWORD n = GetModuleFileNameA(NULL, self_path, (DWORD)sizeof(self_path));
    if (n == 0 || n >= sizeof(self_path)) {
        fail_msg("Could not resolve executable path.");
        return -1;
    }
#else
    ssize_t n = readlink("/proc/self/exe", self_path, sizeof(self_path) - 1);
    if (n <= 0) {
        fail_msg("Could not resolve executable path.");
        return -1;
    }
    self_path[n] = '\0';
#endif
    FILE *fp = fopen(self_path, "rb");
    if (!fp) {
        fail_msg("Could not open launcher executable for payload read.");
        return -1;
    }
#ifdef _WIN32
    _fseeki64(fp, 0, SEEK_END);
    int64_t fsize = _ftelli64(fp);
#else
    fseeko(fp, 0, SEEK_END);
    int64_t fsize = (int64_t)ftello(fp);
#endif
    if (fsize < SFX_FOOTER_SIZE) {
        fclose(fp);
        fail_msg("Executable has no embedded OctaLab payload.");
        return -1;
    }
#ifdef _WIN32
    _fseeki64(fp, fsize - SFX_FOOTER_SIZE, SEEK_SET);
#else
    fseeko(fp, fsize - SFX_FOOTER_SIZE, SEEK_SET);
#endif
    uint8_t footer[SFX_FOOTER_SIZE];
    if (fread(footer, 1, SFX_FOOTER_SIZE, fp) != SFX_FOOTER_SIZE) {
        fclose(fp);
        fail_msg("Failed to read payload footer.");
        return -1;
    }
    if (memcmp(footer, SFX_MAGIC, 15) != 0) {
        fclose(fp);
        fail_msg("Invalid OctaLab SFX footer magic.");
        return -1;
    }
    uint64_t offset = rd_u64(footer + 16);
    uint64_t comp_size = rd_u64(footer + 24);
    memcpy(out_key, footer + 40, 32);
    out_key[32] = '\0';

    if (offset + comp_size > (uint64_t)(fsize - SFX_FOOTER_SIZE)) {
        fclose(fp);
        fail_msg("Payload bounds out of range.");
        return -1;
    }

    uint8_t *buf = (uint8_t *)malloc((size_t)comp_size);
    if (!buf) {
        fclose(fp);
        fail_msg("Out of memory allocating payload buffer.");
        return -1;
    }
#ifdef _WIN32
    _fseeki64(fp, (int64_t)offset, SEEK_SET);
#else
    fseeko(fp, (off_t)offset, SEEK_SET);
#endif
    if (fread(buf, 1, (size_t)comp_size, fp) != (size_t)comp_size) {
        free(buf);
        fclose(fp);
        fail_msg("Failed reading compressed payload.");
        return -1;
    }
    fclose(fp);
    *out_buf = buf;
    *out_size = (size_t)comp_size;
    *out_owned = 1;
    return 0;
#endif
}

/* Fast-path footer read: reads ONLY the 96-byte footer (or Mach-O header)
 * so warm launches NEVER allocate or read hundreds of MB of compressed payload. */
static int read_runtime_key_fast(char out_key[33]) {
    memset(out_key, 0, 33);
#if defined(__APPLE__) && defined(OCTALAB_MACHO_SECTION)
    unsigned long sect_size = 0;
    uint8_t *sect = getsectiondata(&_mh_execute_header, "__DATA", "__octalab_sfx", &sect_size);
    if (!sect || sect_size <= 48 || memcmp(sect, SFX_MAGIC, 15) != 0) return -1;
    memcpy(out_key, sect + 16, 32);
    out_key[32] = '\0';
    return 0;
#else
    char self_path[4096];
#ifdef _WIN32
    DWORD n = GetModuleFileNameA(NULL, self_path, (DWORD)sizeof(self_path));
    if (n == 0 || n >= sizeof(self_path)) return -1;
#else
    ssize_t n = readlink("/proc/self/exe", self_path, sizeof(self_path) - 1);
    if (n <= 0) return -1;
    self_path[n] = '\0';
#endif
    FILE *fp = fopen(self_path, "rb");
    if (!fp) return -1;
#ifdef _WIN32
    _fseeki64(fp, 0, SEEK_END);
    int64_t fsize = _ftelli64(fp);
#else
    fseeko(fp, 0, SEEK_END);
    int64_t fsize = (int64_t)ftello(fp);
#endif
    if (fsize < SFX_FOOTER_SIZE) { fclose(fp); return -1; }
#ifdef _WIN32
    _fseeki64(fp, fsize - SFX_FOOTER_SIZE, SEEK_SET);
#else
    fseeko(fp, fsize - SFX_FOOTER_SIZE, SEEK_SET);
#endif
    uint8_t footer[SFX_FOOTER_SIZE];
    if (fread(footer, 1, SFX_FOOTER_SIZE, fp) != SFX_FOOTER_SIZE) { fclose(fp); return -1; }
    fclose(fp);
    if (memcmp(footer, SFX_MAGIC, 15) != 0) return -1;
    memcpy(out_key, footer + 40, 32);
    out_key[32] = '\0';
    return 0;
#endif
}

static int ensure_runtime_unpacked(char out_dir[4096], int show_ui) {
    char key[33];
    if (read_runtime_key_fast(key) != 0) {
        fail_msg("Executable has no valid embedded OctaLab payload.");
        return -1;
    }

    char base[3500];
    get_runtime_base(base, sizeof(base));
    snprintf(out_dir, 4096, "%s%c%s", base, PATH_SEP, key);

    char ready_file[4096];
    snprintf(ready_file, sizeof(ready_file), "%s%c.octalab-ready", out_dir, PATH_SEP);

    /* Warm-launch fast path: zero payload read, <1ms check */
    if (file_exists(ready_file)) {
        return 0;
    }

    uint8_t *payload = NULL;
    size_t payload_size = 0;
    int owned = 0;
    if (load_embedded_payload(&payload, &payload_size, &owned, key) != 0) {
        return -1;
    }

    char staging[4096];
    snprintf(staging, sizeof(staging), "%s.unpacking-%lu", out_dir,
#ifdef _WIN32
             (unsigned long)GetCurrentProcessId()
#else
             (unsigned long)getpid()
#endif
    );
    int rc = unpack_payload(payload, payload_size, staging, show_ui);
    if (owned) free(payload);
    if (rc != 0) return -1;

    char stage_ready[4096];
    snprintf(stage_ready, sizeof(stage_ready), "%s%c.octalab-ready", staging, PATH_SEP);
    FILE *rf = fopen(stage_ready, "wb");
    if (rf) {
        fputs(key, rf);
        fclose(rf);
    }
    /* Atomic publish into final runtime directory */
    if (rename(staging, out_dir) != 0) {
        if (!file_exists(ready_file)) {
            /* Fallback: use staging directly if rename collided */
            snprintf(out_dir, 4096, "%s", staging);
        }
    }
    return 0;
}

#ifdef _WIN32
static void append_quoted_arg(char *dst, size_t cap, const char *arg) {
    size_t cur = strlen(dst);
    if (cur + 4 >= cap) return;
    if (cur > 0) dst[cur++] = ' ';
    dst[cur++] = '"';
    for (const char *p = arg; *p && cur + 4 < cap; ++p) {
        if (*p == '"') {
            dst[cur++] = '\\';
            dst[cur++] = '"';
        } else {
            dst[cur++] = *p;
        }
    }
    dst[cur++] = '"';
    dst[cur] = '\0';
}
#endif

int main(int argc, char **argv) {
    int show_ui = 1;
    for (int i = 1; i < argc; ++i) {
        if (strcmp(argv[i], "--headless-check") == 0 ||
            strcmp(argv[i], "--smoke-test") == 0 ||
            strcmp(argv[i], "--list") == 0 ||
            strcmp(argv[i], "--help") == 0 ||
            strcmp(argv[i], "-h") == 0) {
            show_ui = 0;
        }
    }
    char rt[4096];
    if (ensure_runtime_unpacked(rt, show_ui) != 0) {
        return 1;
    }

    char py_exe[4096];
    char launch_py[4096];
    char oct_exe[4096];
    char octc_exe[4096];

#ifdef _WIN32
    snprintf(py_exe, sizeof(py_exe), "%s\\env\\python.exe", rt);
    snprintf(launch_py, sizeof(launch_py), "%s\\octalab\\launch_octalab.py", rt);
    snprintf(oct_exe, sizeof(oct_exe), "%s\\octave\\mingw64\\bin\\octave-cli.exe", rt);
    if (!file_exists(oct_exe)) {
        snprintf(oct_exe, sizeof(oct_exe), "%s\\env\\Library\\bin\\octave-cli.exe", rt);
    }
    snprintf(octc_exe, sizeof(octc_exe), "%s\\octc\\octc.exe", rt);

    SetEnvironmentVariableA("PYTHONUTF8", "1");
    SetEnvironmentVariableA("PYTHONNOUSERSITE", "1");
    SetEnvironmentVariableA("CONDA_DLL_SEARCH_MODIFICATION_ENABLE", "1");
    SetEnvironmentVariableA("OCTALAB_BUNDLED", "1");
    if (file_exists(oct_exe)) SetEnvironmentVariableA("OCTALAB_OCTAVE", oct_exe);
    if (file_exists(octc_exe)) SetEnvironmentVariableA("OCTALAB_OCTC", octc_exe);

    char oct_home[4096];
    snprintf(oct_home, sizeof(oct_home), "%s\\octave\\mingw64", rt);
    if (file_exists(oct_home)) SetEnvironmentVariableA("OCTAVE_HOME", oct_home);

    /* Prepend bundled conda-forge Python DLL dirs and octc dir to PATH.
     * Deliberately do NOT add octave\mingw64\bin here because Octave ships
     * MinGW Qt6 DLLs that would collide with MSVC PyQt6! Octave finds its
     * own DLLs next to octave-cli.exe automatically. */
    char old_path[16384];
    DWORD old_len = GetEnvironmentVariableA("PATH", old_path, (DWORD)sizeof(old_path));
    if (old_len >= sizeof(old_path)) old_len = 0;
    old_path[old_len] = '\0';
    char new_path[32768];
    snprintf(
        new_path, sizeof(new_path),
        "%s\\env;%s\\env\\Library\\bin;%s\\env\\Scripts;%s\\octc;%s",
        rt, rt, rt, rt, old_path
    );
    SetEnvironmentVariableA("PATH", new_path);

    char cmdline[32768];
    cmdline[0] = '\0';
    append_quoted_arg(cmdline, sizeof(cmdline), py_exe);
    append_quoted_arg(cmdline, sizeof(cmdline), launch_py);
    for (int i = 1; i < argc; ++i) {
        append_quoted_arg(cmdline, sizeof(cmdline), argv[i]);
    }

    STARTUPINFOA si;
    PROCESS_INFORMATION pi;
    memset(&si, 0, sizeof(si));
    memset(&pi, 0, sizeof(pi));
    si.cb = sizeof(si);

    if (!CreateProcessA(py_exe, cmdline, NULL, NULL, TRUE, 0, NULL, NULL, &si, &pi)) {
        fail_msg("Failed to start bundled Python runtime.");
        return 1;
    }
    WaitForSingleObject(pi.hProcess, INFINITE);
    DWORD exit_code = 1;
    GetExitCodeProcess(pi.hProcess, &exit_code);
    CloseHandle(pi.hProcess);
    CloseHandle(pi.hThread);
    return (int)exit_code;
#else
    snprintf(py_exe, sizeof(py_exe), "%s/env/bin/python3", rt);
    if (!file_exists(py_exe)) {
        snprintf(py_exe, sizeof(py_exe), "%s/env/bin/python", rt);
    }
    snprintf(launch_py, sizeof(launch_py), "%s/octalab/launch_octalab.py", rt);
    snprintf(oct_exe, sizeof(oct_exe), "%s/env/bin/octave-cli", rt);
    snprintf(octc_exe, sizeof(octc_exe), "%s/octc/octc", rt);

    setenv("PYTHONUTF8", "1", 1);
    setenv("PYTHONNOUSERSITE", "1", 1);
    setenv("OCTALAB_BUNDLED", "1", 1);
    if (file_exists(oct_exe)) setenv("OCTALAB_OCTAVE", oct_exe, 1);
    if (file_exists(octc_exe)) setenv("OCTALAB_OCTC", octc_exe, 1);

    char oct_home[4096];
    snprintf(oct_home, sizeof(oct_home), "%s/env", rt);
    setenv("OCTAVE_HOME", oct_home, 1);

#ifdef __APPLE__
    /* Relocated conda-forge Octave Mach-O libs live in env/lib and env/lib/octave/<ver>.
     * DYLD_FALLBACK_LIBRARY_PATH only resolves missing relocated paths and never shadows
     * PyQt6's own @loader_path/@rpath Qt6 frameworks. */
    char dyld_fb[16384];
    snprintf(dyld_fb, sizeof(dyld_fb), "%s/env/lib", rt);
    char oct_lib_root[4096];
    snprintf(oct_lib_root, sizeof(oct_lib_root), "%s/env/lib/octave", rt);
    DIR *od = opendir(oct_lib_root);
    if (od) {
        struct dirent *de;
        while ((de = readdir(od)) != NULL) {
            if (de->d_name[0] == '.') continue;
            size_t cur = strlen(dyld_fb);
            snprintf(dyld_fb + cur, sizeof(dyld_fb) - cur, ":%s/%s", oct_lib_root, de->d_name);
        }
        closedir(od);
    }
    const char *old_dyld = getenv("DYLD_FALLBACK_LIBRARY_PATH");
    if (old_dyld && old_dyld[0]) {
        size_t cur = strlen(dyld_fb);
        snprintf(dyld_fb + cur, sizeof(dyld_fb) - cur, ":%s", old_dyld);
    }
    setenv("DYLD_FALLBACK_LIBRARY_PATH", dyld_fb, 1);
#endif

    const char *old_path = getenv("PATH");
    char new_path[16384];
    snprintf(new_path, sizeof(new_path), "%s/env/bin:%s/octc:%s", rt, rt, old_path ? old_path : "/usr/bin:/bin");
    setenv("PATH", new_path, 1);

    char **new_argv = (char **)calloc((size_t)(argc + 3), sizeof(char *));
    if (!new_argv) return 1;
    new_argv[0] = py_exe;
    new_argv[1] = launch_py;
    for (int i = 1; i < argc; ++i) {
        new_argv[i + 1] = argv[i];
    }
    new_argv[argc + 1] = NULL;
    execv(py_exe, new_argv);
    fail_msg("execv failed starting bundled Python runtime.");
    return 127;
#endif
}
