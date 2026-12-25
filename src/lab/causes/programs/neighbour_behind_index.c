/* Two arrays, one right behind the other. The first is read from its end, a[16 + i] for i from -16 to -1, so the address
   without the index is where the second begins. Hard, because that address looks like a place that is read: whoever
   believes it takes both arrays for one and reaches the second through the first. */
extern int printf(const char *, ...);
#define APART __attribute__((noinline))

unsigned char bytes[16] = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16};
unsigned char marks[16] = {100, 101, 102, 103};
int numbers[8] = {5, 6, 7, 8, 9, 10, 11, 12};
int others[8] = {1000, 2000, 3000, 4000};
unsigned long sum;

APART unsigned char bytes_from_the_end(long k)
{
    unsigned char v = marks[k & 3];
    for (long i = 0; i < 16; i++)
        sum += bytes[i] + (v ^ bytes[i]);
    return v;
}

APART int numbers_from_the_end(long k)
{
    int v = others[k & 3];
    for (long i = 0; i < 8; i++)
        sum += numbers[i] ^ v;
    return v;
}

int main(void)
{
    for (long k = 0; k < 4; k++) {
        int v = bytes_from_the_end(k);
        int w = numbers_from_the_end(k);
        printf("%d %d %lu\n", v, w, sum);
    }
    return 0;
}
