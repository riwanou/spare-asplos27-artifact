#include "bench_common.h"

/* Memory: growth of the system's anonymous memory, in KB, once every thread
 * has read the area. */
static double anon_kb(void) {
  FILE *f = fopen("/proc/meminfo", "r");
  char line[256];
  long kb = -1;
  assert(f);
  while (kb < 0 && fgets(line, sizeof(line), f))
    sscanf(line, "AnonPages: %ld kB", &kb);
  fclose(f);
  return (double)kb;
}

int main(int argc, char **argv) {
  common_init(argc, argv);
  FILE *csv = csv_open("mem", "mem_used");
  for (int round = 0; round < rounds; round++) {
    double before = anon_kb();
    map_area();
    run_threads(reader);
    csv_write(csv, round, anon_kb() - before, repl_enabled ? "mem_repl" : "mem");
    munmap(array, size);
  }
  fclose(csv);
  return 0;
}
