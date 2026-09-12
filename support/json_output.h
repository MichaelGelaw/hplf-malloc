#ifndef HPLF_JSON_OUTPUT_H
#define HPLF_JSON_OUTPUT_H

#include <stdio.h>

/* Emit a JSON string without allocation or trusting environment text. */
static inline int hplf_json_write_string(FILE *output, const char *text)
{
    const unsigned char *cursor = (const unsigned char *)text;

    if (fputc('"', output) == EOF) {
        return 0;
    }
    for (; *cursor != '\0'; ++cursor) {
        if (*cursor == '"' || *cursor == '\\') {
            if (fputc('\\', output) == EOF || fputc(*cursor, output) == EOF) {
                return 0;
            }
        } else if (*cursor < 0x20) {
            if (fprintf(output, "\\u%04x", (unsigned int)*cursor) < 0) {
                return 0;
            }
        } else if (fputc(*cursor, output) == EOF) {
            return 0;
        }
    }
    return fputc('"', output) != EOF;
}

#endif
