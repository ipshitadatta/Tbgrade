// 8 assertions mined by Gemini 3.5 Flash-Lite, each accepted by the simulator rule (compiles, 0 firings on the original
// across 69 tests, fires on its mutant). Full text of each is in results/mined_assertions.json when you re-run mine_run.py.
// L268 NEG  arready_i : ((fetch_st == FETCH_AR) && arready_i) |=> (!arvalid_i && rready_i)
// L278 DEL  rready_i  : (rvalid_i && rready_i) |=> !rready_i
// L341 NEG  awready_d : (awvalid_d && awready_d) |=> !awvalid_d
// L348 NEG  wready_d  : ((mem_st == MEM_W) && wready_d && wvalid_d) |=> (wvalid_d == 1'b0)
// L355 NEG  bvalid_d  : ($past(bready_d) && !bready_d) |-> $past(bvalid_d)
// L356 DEL  bready_d  : (bvalid_d && bready_d) |=> !bready_d
// L365 NEG  arready_d : (arvalid_d && arready_d) |=> !arvalid_d
// L373 DEL  rready_d  : (rvalid_d && rready_d) |=> !rready_d
