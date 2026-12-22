#include "bench_common.h"

/* Page-table updates: every thread reads the area, then one unmaps it page by
 * page. Mean time of a munmap, in ms. A replicating process does it a second
 * time on an area that is not replicated.
 *   VARIANT   baseline (vanilla kernel), off or on, names the csv and tags */
static double munmap_ms;

static void *worker(void *arg) {
  reader(arg);
  if (arg == 0) {
    double start = now_ms();
    for (size_t i = 0; i < size; i += PAGE_SIZE)
      munmap(array + i, PAGE_SIZE);
    munmap_ms = (now_ms() - start) / (double)(size / PAGE_SIZE);
  }
  return NULL;
}

static void run_rounds(FILE *csv, const char *tag) {
  for (int round = 0; round < rounds; round++) {
    map_area();
    run_threads(worker);
    csv_write(csv, round, munmap_ms, tag);
  }
}

int main(int argc, char **argv) {
  common_init(argc, argv);

  const char *variant = getenv("VARIANT");
  char name[64], tag[64], nodes[16] = "";
  snprintf(name, sizeof(name), "pgtable_sync_%s", variant ? variant : "baseline");
  if (active_nodes < nsockets)
    snprintf(nodes, sizeof(nodes), "_%un", active_nodes);

  FILE *csv = csv_open(name, "elapsed_ms");
  if (repl_enabled) {
    snprintf(tag, sizeof(tag), "pgtable_sync_repl%s", nodes);
    run_rounds(csv, tag);
    repl_enabled = 0;
    snprintf(tag, sizeof(tag), "pgtable_sync_norepl%s", nodes);
    run_rounds(csv, tag);
  } else {
    run_rounds(csv, name);
  }
  fclose(csv);
  return 0;
}
