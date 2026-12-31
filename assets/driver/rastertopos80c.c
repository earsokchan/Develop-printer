/*
 * rastertopos80c - Universal macOS CUPS raster filter for POS-80C thermal printers.
 *
 * Converts application/vnd.cups-raster streams into standard ESC/POS raster
 * graphics (GS v 0) with safe whitespace trimming, page/doc cut support, and
 * optional cash drawer kick pulses. Built as a replacement for proprietary
 * rastertosnailep binaries that crash with SIGSEGV on blank trailing rows.
 *
 * Copyright (c) 2026 @earsokchan (www.earsokchan.dev)
 */

#include <cups/cups.h>
#include <cups/ppd.h>
#include <cups/raster.h>
#include <fcntl.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define MAX_PRINTER_DOTS 576u      /* 72 mm printable width @ 203 dpi */
#define MAX_BAND_ROWS    24u       /* Safe band height for small printer SRAM */
#define MAX_PAGE_HEIGHT  20000u    /* Safety bound for abnormal custom pages */

static volatile sig_atomic_t g_cancelled = 0;

static void handle_signal(int sig) {
    (void)sig;
    g_cancelled = 1;
}

static void write_all(const uint8_t *buf, size_t len) {
    if (len == 0 || g_cancelled) {
        return;
    }
    (void)fwrite(buf, 1, len, stdout);
}

static void send_init(void) {
    static const uint8_t cmd[] = { 0x1B, 0x40 }; /* ESC @ */
    write_all(cmd, sizeof(cmd));
}

static void send_feed_dots(unsigned int dots) {
    while (dots > 0 && !g_cancelled) {
        uint8_t step = (dots > 255u) ? 255u : (uint8_t)dots;
        uint8_t cmd[3] = { 0x1B, 0x4A, step }; /* ESC J n */
        write_all(cmd, sizeof(cmd));
        dots -= step;
    }
}

static void send_feed_lines(unsigned int lines) {
    if (lines == 0) {
        return;
    }
    while (lines > 0 && !g_cancelled) {
        uint8_t step = (lines > 255u) ? 255u : (uint8_t)lines;
        uint8_t cmd[3] = { 0x1B, 0x64, step }; /* ESC d n */
        write_all(cmd, sizeof(cmd));
        lines -= step;
    }
}

static void send_cut(int cut_type) {
    /* 0 = none, 1 = partial cut, 2 = full cut */
    if (cut_type == 1) {
        uint8_t cmd[4] = { 0x1D, 0x56, 0x42, 0x00 }; /* GS V B 0 (feed & partial cut) */
        write_all(cmd, sizeof(cmd));
    } else if (cut_type == 2) {
        uint8_t cmd[3] = { 0x1D, 0x56, 0x00 }; /* GS V 0 (full cut) */
        write_all(cmd, sizeof(cmd));
    }
}

static void send_cash_drawer(int pin) {
    /* pin: 0 = connector pin 2, 1 = connector pin 5 */
    uint8_t cmd[5] = { 0x1B, 0x70, (uint8_t)(pin & 1), 0x19, 0xFA }; /* ESC p m t1 t2 */
    write_all(cmd, sizeof(cmd));
}

static int parse_leading_digit(const char *choice) {
    if (!choice || choice[0] < '0' || choice[0] > '9') {
        return 0;
    }
    return choice[0] - '0';
}

static int get_ppd_choice_digit(ppd_file_t *ppd, const char *opt_name, const char *fallback_name, int def_val) {
    if (!ppd) {
        return def_val;
    }
    ppd_choice_t *c = ppdFindMarkedChoice(ppd, opt_name);
    if (!c && fallback_name) {
        c = ppdFindMarkedChoice(ppd, fallback_name);
    }
    if (!c || !c->choice[0]) {
        return def_val;
    }
    return parse_leading_digit(c->choice);
}

static int get_ppd_brightness(ppd_file_t *ppd) {
    if (!ppd) {
        return 0;
    }
    ppd_choice_t *c = ppdFindMarkedChoice(ppd, "Brightness");
    if (!c || !c->choice[0]) {
        return 0;
    }
    return atoi(c->choice);
}

/*
 * Convert a single pixel at column x into darkness value 0 (white) .. 255 (black).
 * Handles all CUPS raster color spaces emitted by macOS cgpdftoraster.
 */
static unsigned int pixel_darkness(const uint8_t *row, unsigned int x, const cups_page_header2_t *hdr) {
    unsigned int bpc = hdr->cupsBitsPerColor;
    unsigned int bpp = hdr->cupsBitsPerPixel;
    unsigned int cs = hdr->cupsColorSpace;

    if (bpc == 1 && bpp == 1) {
        unsigned int byte_val = row[x >> 3];
        unsigned int bit = (byte_val >> (7u - (x & 7u))) & 1u;
        if (cs == CUPS_CSPACE_W || cs == CUPS_CSPACE_SW) {
            return bit ? 0u : 255u; /* 1 = white, 0 = black */
        }
        return bit ? 255u : 0u; /* K / subtractive: 1 = black */
    }

    if (bpc == 8) {
        unsigned int step = bpp / 8u;
        if (step == 0) {
            step = 1;
        }
        const uint8_t *px = row + (size_t)x * step;

        if (cs == CUPS_CSPACE_K) {
            return px[0]; /* 0 = white, 255 = black */
        }
        if (cs == CUPS_CSPACE_W || cs == CUPS_CSPACE_SW) {
            return 255u - px[0]; /* 0 = black, 255 = white */
        }
        if (cs == CUPS_CSPACE_RGB || cs == CUPS_CSPACE_SRGB || cs == CUPS_CSPACE_RGBW) {
            unsigned int lum = (px[0] * 299u + px[1] * 587u + px[2] * 114u) / 1000u;
            return (lum > 255u) ? 0u : (255u - lum);
        }
        if (cs == CUPS_CSPACE_RGBA && step >= 4u) {
            unsigned int a = px[3];
            unsigned int r = (px[0] * a + 255u * (255u - a)) / 255u;
            unsigned int g = (px[1] * a + 255u * (255u - a)) / 255u;
            unsigned int b = (px[2] * a + 255u * (255u - a)) / 255u;
            unsigned int lum = (r * 299u + g * 587u + b * 114u) / 1000u;
            return (lum > 255u) ? 0u : (255u - lum);
        }
        if (cs == CUPS_CSPACE_CMYK && step >= 4u) {
            unsigned int c = px[0], m = px[1], y = px[2], k = px[3];
            unsigned int ink = (c * 299u + m * 587u + y * 114u) / 1000u;
            unsigned int d = k + ((255u - k) * ink) / 255u;
            return (d > 255u) ? 255u : d;
        }
        /* Default fallback for 1-channel unknown spaces: assume subtractive ink */
        return px[0];
    }

    return 0u;
}

static void print_raster_band(const uint8_t *mono, unsigned int width_bytes, unsigned int y_start, unsigned int rows) {
    if (rows == 0 || g_cancelled) {
        return;
    }
    uint8_t header[8];
    header[0] = 0x1D; /* GS */
    header[1] = 0x76; /* v */
    header[2] = 0x30; /* 0 */
    header[3] = 0x00; /* m = normal density */
    header[4] = (uint8_t)(width_bytes & 0xFFu);
    header[5] = (uint8_t)((width_bytes >> 8) & 0xFFu);
    header[6] = (uint8_t)(rows & 0xFFu);
    header[7] = (uint8_t)((rows >> 8) & 0xFFu);

    write_all(header, sizeof(header));
    write_all(mono + (size_t)y_start * width_bytes, (size_t)rows * width_bytes);
}

int main(int argc, char *argv[]) {
    if (argc < 6 || argc > 7) {
        fprintf(stderr, "Usage: %s job-id user title copies options [file]\n", argv[0]);
        return 1;
    }

    signal(SIGTERM, handle_signal);
    signal(SIGINT, handle_signal);
    signal(SIGPIPE, SIG_IGN);

    int fd = 0;
    if (argc == 7 && strcmp(argv[6], "-") != 0) {
        fd = open(argv[6], O_RDONLY);
        if (fd < 0) {
            perror("ERROR: Unable to open raster file");
            return 1;
        }
    }

    int num_options = 0;
    cups_option_t *options = NULL;
    if (argv[5] && argv[5][0]) {
        num_options = cupsParseOptions(argv[5], 0, &options);
    }

    const char *ppd_path = getenv("PPD");
    ppd_file_t *ppd = NULL;
    if (ppd_path && ppd_path[0]) {
        ppd = ppdOpenFile(ppd_path);
        if (ppd) {
            ppdMarkDefaults(ppd);
            cupsMarkOptions(ppd, num_options, options);
        }
    }

    int page_cut_type = get_ppd_choice_digit(ppd, "PageCutType", "pageCutType", 1);
    int doc_cut_type = get_ppd_choice_digit(ppd, "DocCutType", "docCutType", 0);
    int feed_cut_lines = get_ppd_choice_digit(ppd, "FeedCutAfterJobEnd", NULL, 0);
    int drawer1 = get_ppd_choice_digit(ppd, "CashDrawer1Setting", NULL, 0);
    int drawer2 = get_ppd_choice_digit(ppd, "CashDrawer2Setting", NULL, 0);
    int brightness = get_ppd_brightness(ppd);

    /*
     * Darkness threshold in 0..255 (lower threshold = bolder Khmer/thin text).
     * Brightness option (-2..+2 or similar) shifts threshold mildly.
     */
    int threshold = 118 + brightness * 10;
    if (threshold < 40) threshold = 40;
    if (threshold > 220) threshold = 220;

    cups_raster_t *ras = cupsRasterOpen(fd, CUPS_RASTER_READ);
    if (!ras) {
        fprintf(stderr, "ERROR: Unable to open CUPS raster stream.\n");
        if (ppd) ppdClose(ppd);
        if (options) cupsFreeOptions(num_options, options);
        if (fd != 0) close(fd);
        return 1;
    }

    cups_page_header2_t hdr;
    int page = 0;
    int printed_any = 0;

    send_init();

    if (drawer1 == 1) send_cash_drawer(0);
    if (drawer2 == 1) send_cash_drawer(1);

    while (!g_cancelled && cupsRasterReadHeader2(ras, &hdr)) {
        page++;
        fprintf(stderr, "PAGE: %d 1\n", page);
        fflush(stderr);

        unsigned int src_w = hdr.cupsWidth;
        unsigned int src_h = hdr.cupsHeight;
        unsigned int bpl = hdr.cupsBytesPerLine;

        if (src_w == 0 || src_h == 0 || bpl == 0) {
            continue;
        }
        if (src_h > MAX_PAGE_HEIGHT) {
            src_h = MAX_PAGE_HEIGHT;
        }

        unsigned int out_w = (src_w > MAX_PRINTER_DOTS) ? MAX_PRINTER_DOTS : src_w;
        unsigned int out_bpl = (out_w + 7u) / 8u;
        /* Center narrow pages only if slightly smaller than 576? Keep left-aligned for receipts. */

        uint8_t *line_buf = (uint8_t *)malloc(bpl);
        uint8_t *mono = (uint8_t *)calloc((size_t)src_h * out_bpl, 1);
        if (!line_buf || !mono) {
            fprintf(stderr, "ERROR: Out of memory allocating raster buffer.\n");
            free(line_buf);
            free(mono);
            cupsRasterClose(ras);
            if (ppd) ppdClose(ppd);
            if (options) cupsFreeOptions(num_options, options);
            if (fd != 0) close(fd);
            return 1;
        }

        int first_nonblank = -1;
        int last_nonblank = -1;

        for (unsigned int y = 0; y < src_h; y++) {
            unsigned int got = cupsRasterReadPixels(ras, line_buf, bpl);
            if (got != bpl || g_cancelled) {
                if (got == 0) {
                    break;
                }
            }
            uint8_t *dst = mono + (size_t)y * out_bpl;
            int row_has_ink = 0;
            for (unsigned int x = 0; x < out_w; x++) {
                if ((int)pixel_darkness(line_buf, x, &hdr) >= threshold) {
                    dst[x >> 3] |= (uint8_t)(0x80u >> (x & 7u));
                    row_has_ink = 1;
                }
            }
            if (row_has_ink) {
                if (first_nonblank < 0) first_nonblank = (int)y;
                last_nonblank = (int)y;
            }
        }

        free(line_buf);

        unsigned int copies = (hdr.NumCopies > 0) ? hdr.NumCopies : 1u;
        for (unsigned int c = 0; c < copies && !g_cancelled; c++) {
            if (last_nonblank >= 0) {
                unsigned int y_start = (first_nonblank > 16) ? (unsigned int)(first_nonblank - 16) : 0u;
                unsigned int y_end = (unsigned int)last_nonblank + 1u;

                /* Output in safe 24-row bands to keep printer RAM happy. */
                unsigned int y = y_start;
                while (y < y_end && !g_cancelled) {
                    unsigned int rows = y_end - y;
                    if (rows > MAX_BAND_ROWS) {
                        rows = MAX_BAND_ROWS;
                    }
                    print_raster_band(mono, out_bpl, y, rows);
                    y += rows;
                }

                /* Feed cleanly past print head to cutter position */
                send_feed_dots(120u);
                if (feed_cut_lines > 0) {
                    send_feed_lines((unsigned int)feed_cut_lines);
                }
                if (page_cut_type > 0) {
                    send_cut(page_cut_type);
                }
                printed_any = 1;
            } else {
                fprintf(stderr, "INFO: Skipped blank page %d.\n", page);
            }
        }

        free(mono);
    }

    if (!g_cancelled && printed_any) {
        if (doc_cut_type > 0 && page_cut_type == 0) {
            send_cut(doc_cut_type);
        }
        if (drawer1 == 2) send_cash_drawer(0);
        if (drawer2 == 2) send_cash_drawer(1);
    }

    fflush(stdout);
    cupsRasterClose(ras);
    if (ppd) ppdClose(ppd);
    if (options) cupsFreeOptions(num_options, options);
    if (fd != 0) close(fd);

    fprintf(stderr, "INFO: Ready to print.\n");
    return g_cancelled ? 1 : 0;
}

