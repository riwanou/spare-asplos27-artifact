#include "bench_common.h"

/* First access: time for every thread to read the area once, in ms. */
int main(int argc, char **argv) {
  common_init(argc, argv);
  FILE *csv = csv_open("alloc", "elapsed_ms");
  for (int round = 0; round < rounds; round++) {
    map_area();
    double start = now_ms();
    run_threads(reader);
    csv_write(csv, round, now_ms() - start, "alloc");
    munmap(array, size);
  }
  fclose(csv);
  return 0;
}
