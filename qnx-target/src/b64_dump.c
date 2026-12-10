/*
 * b64_dump.c
 *
 * Minimal zero-dependency Base64 stream helper for QNX 8.0 QEMU targets.
 * Exfiltrates binary .kev kernel trace buffers or diagnostic snapshots cleanly
 * over COM2 (/dev/ser2) or stdout so no multi-GB virtual disk is required.
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static const char B64_TABLE[] =
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

int main(int argc, char **argv) {
    if (argc < 3) {
        fprintf(stderr, "Usage: b64_dump <input_file> <label> [out_device]\n");
        return 1;
    }

    const char *in_path = argv[1];
    const char *label = argv[2];
    const char *out_path = (argc >= 4) ? argv[3] : "/dev/ser2";

    FILE *fin = fopen(in_path, "rb");
    if (!fin) {
        perror("fopen input");
        return 1;
    }

    FILE *fout = fopen(out_path, "wb");
    if (!fout) {
        fout = stdout;
    }

    fprintf(fout, "\n===QNX_LENS_BEGIN:%s===\n", label);

    unsigned char in_buf[3];
    size_t col = 0;
    while (1) {
        size_t n = fread(in_buf, 1, 3, fin);
        if (n == 0) break;

        unsigned char b0 = in_buf[0];
        unsigned char b1 = (n > 1) ? in_buf[1] : 0;
        unsigned char b2 = (n > 2) ? in_buf[2] : 0;

        char out[4];
        out[0] = B64_TABLE[(b0 >> 2) & 0x3F];
        out[1] = B64_TABLE[((b0 & 0x03) << 4) | ((b1 >> 4) & 0x0F)];
        out[2] = (n > 1) ? B64_TABLE[((b1 & 0x0F) << 2) | ((b2 >> 6) & 0x03)] : '=';
        out[3] = (n > 2) ? B64_TABLE[b2 & 0x3F] : '=';

        fwrite(out, 1, 4, fout);
        col += 4;
        if (col >= 76) {
            fputc('\n', fout);
            col = 0;
        }
    }

    if (col > 0) fputc('\n', fout);
    fprintf(fout, "===QNX_LENS_END:%s===\n", label);
    fflush(fout);

    if (fout != stdout) fclose(fout);
    fclose(fin);
    return 0;
}
