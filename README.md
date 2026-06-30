# Hướng Dẫn Chạy MILP Edge-Time

Thư mục này dùng để giải các instance truck-drone với vận tốc truck phụ thuộc cạnh và khoảng thời gian, đọc từ các file:

- Instance chính: `instance_time_dependent/*.txt`
- Vận tốc cơ sở theo cạnh: `instance_time_dependent/*.vmax_ij.txt`
- Hệ số thời gian theo cạnh và slot: `instance_time_dependent/*.theta_ijl.txt`
- Tham số drone/cold-chain/truck capacity: `config_edge_sample.json`

Solver chính là:

```powershell
milp_time_depentdent\mssvtde_solver_edge_time.py
```

Runner chạy hàng loạt song song là:

```powershell
milp_time_depentdent\run_parallel_fixed_batch.py
```

## Yêu Cầu Môi Trường

Cần Python có `docplex` và CPLEX Python API. File `run_parallel_fixed_batch.py` hiện ưu tiên CPLEX Studio ở:

```text
C:\Program Files\IBM\ILOG\CPLEX_Studio221
```

Nếu máy khác cài CPLEX ở đường dẫn khác, sửa hai dòng đầu trong `run_parallel_fixed_batch.py`:

```python
CPLEX_STUDIO_PY39 = r"C:\Program Files\IBM\ILOG\CPLEX_Studio221\cplex\python\3.9\x64_win64"
CPLEX_STUDIO_BIN = r"C:\Program Files\IBM\ILOG\CPLEX_Studio221\cplex\bin\x64_win64"
```

Kiểm tra cú pháp:

```powershell
python -m py_compile milp_time_depentdent\mssvtde_solver_edge_time.py
python -m py_compile milp_time_depentdent\run_parallel_fixed_batch.py
```

Xem các tham số runner:

```powershell
python milp_time_depentdent\run_parallel_fixed_batch.py --help
```

## Chạy Một Instance Đơn

Ví dụ chạy `10.5.1.txt` trong 30 phút:

```powershell
python milp_time_depentdent\mssvtde_solver_edge_time.py `
  --config milp_time_depentdent\config_edge_sample.json `
  --instance milp_time_depentdent\instance_time_dependent\10.5.1.txt `
  --time-limit 1800 `
  --json-out milp_time_depentdent\result\test_10.5.1.json
```

Nếu muốn giới hạn CPLEX memory/thread khi chạy đơn:

```powershell
python milp_time_depentdent\mssvtde_solver_edge_time.py `
  --config milp_time_depentdent\config_edge_sample.json `
  --instance milp_time_depentdent\instance_time_dependent\10.5.1.txt `
  --time-limit 18000 `
  --cplex-threads 1 `
  --cplex-workmem-mb 512 `
  --cplex-treememory-mb 4096 `
  --cplex-nodefile 3 `
  --cplex-memory-emphasis `
  --json-out milp_time_depentdent\result\test_10.5.1_mem.json
```

## Chạy Batch Theo Số Khách Hàng

Tham số `--customer-counts` nhận danh sách số khách hàng. Ví dụ `10,20` sẽ tìm:

```text
10.*.txt
20.*.txt
```

trong thư mục `instance_time_dependent`.

Ví dụ chạy các instance `10.*` và `20.*`, song song 4 luồng, dùng nguyên số truck/drone ghi trong từng file instance:

```powershell
python milp_time_depentdent\run_parallel_fixed_batch.py `
  --config milp_time_depentdent\config_edge_sample.json `
  --instances-dir milp_time_depentdent\instance_time_dependent `
  --out-dir milp_time_depentdent\result\batch_10_20_default `
  --customer-counts 10,20 `
  --workers 4 `
  --time-limit 18000
```

Nếu không truyền `--customer-counts`, runner dùng `--pattern`. Ví dụ chạy tất cả instance chính:

```powershell
python milp_time_depentdent\run_parallel_fixed_batch.py `
  --config milp_time_depentdent\config_edge_sample.json `
  --instances-dir milp_time_depentdent\instance_time_dependent `
  --out-dir milp_time_depentdent\result\batch_all `
  --pattern *.txt `
  --workers 4
```

## Override Số Truck Và Drone

Mặc định runner giữ nguyên:

```text
trucks_count
drones_count
```

trong từng file instance.

Nếu muốn override, truyền:

- `--truck-count N`
- `--drone-count M`

Ví dụ chạy các instance `10.*` với 2 truck và 3 drone:

```powershell
python milp_time_depentdent\run_parallel_fixed_batch.py `
  --config milp_time_depentdent\config_edge_sample.json `
  --instances-dir milp_time_depentdent\instance_time_dependent `
  --out-dir milp_time_depentdent\result\batch_10_2truck_3drone `
  --customer-counts 10 `
  --truck-count 2 `
  --drone-count 3 `
  --workers 4 `
  --time-limit 18000
```

Alias `--dron-count` cũng được hỗ trợ tương đương `--drone-count`.

Khi override, runner không sửa file gốc. Nó tạo bản instance tạm tại:

```text
<out-dir>\instance_variants
```

và copy kèm các file `.vmax_ij.txt`, `.theta_ijl.txt` tương ứng.

## Cấu Hình Memory Và Song Song

Các tham số quan trọng:

- `--workers`: số instance chạy song song.
- `--time-limit`: giới hạn thời gian cho mỗi instance, tính bằng giây.
- `--cplex-threads`: số thread CPLEX cho mỗi worker. Khi chạy nhiều worker nên để `1`.
- `--cplex-workmem-mb`: working memory cho thuật toán nội bộ CPLEX.
- `--cplex-treememory-mb`: giới hạn bộ nhớ search tree của MIP.
- `--cplex-nodefile`: cách lưu node file. Giá trị `3` là compressed node file trên disk.
- `--cplex-memory-emphasis` hoặc `--no-cplex-memory-emphasis`: bật/tắt chế độ ưu tiên tiết kiệm bộ nhớ.

Cấu hình khuyến nghị khi chạy song song 3-4 worker:

```powershell
--cplex-threads 1 `
--cplex-workmem-mb 512 `
--cplex-treememory-mb 4096 `
--cplex-nodefile 3 `
--cplex-memory-emphasis
```

Ví dụ chạy `10.*` với 3 worker, tối đa 5 giờ mỗi instance:

```powershell
python milp_time_depentdent\run_parallel_fixed_batch.py `
  --config milp_time_depentdent\config_edge_sample.json `
  --instances-dir milp_time_depentdent\instance_time_dependent `
  --out-dir milp_time_depentdent\result\batch_10_3w_5h `
  --customer-counts 10 `
  --workers 3 `
  --time-limit 18000 `
  --cplex-threads 1 `
  --cplex-workmem-mb 512 `
  --cplex-treememory-mb 4096 `
  --cplex-nodefile 3 `
  --cplex-memory-emphasis
```

Nếu CPLEX dừng vì time limit hoặc memory limit nhưng đã tìm được incumbent, output vẫn ghi nghiệm feasible tốt nhất mà CPLEX trả về.

## Output

Mỗi batch tạo các file trong `--out-dir`:

- `summary_*.csv`: bảng tổng hợp tất cả instance.
- `config_used_*.json`: bản copy config đã dùng.
- `*.json`: kết quả chi tiết từng instance.
- `*.txt`: báo cáo đọc nhanh từng instance.
- `cplex_work/`: thư mục node file của CPLEX.
- `instance_variants/`: chỉ có khi override truck/drone.

Các trường JSON quan trọng:

- `status`: trạng thái solve.
- `objective_Cmax`: makespan.
- `total_wait_time`: tổng thời gian chờ.
- `routes_tech`: tuyến truck/technician.
- `routes_drone`: tuyến drone.
- `waiting_times`: thời gian chờ theo khách hàng.
- `energies`: năng lượng drone theo trip được sử dụng.
- `solution_available`: solver có trả solution object hay không.
- `selected_arc_counts`: số arc được chọn.
- `solve_details`: chi tiết CPLEX như gap, best bound, nodes, iterations.
- `memory_end_mb`: RAM cuối và peak RAM đo được theo process.

Đổi MB sang GB bằng cách chia cho `1024`.

## Lưu Ý

- File instance chính phải có cùng stem với hai file edge-time. Ví dụ:
  - `10.5.1.txt`
  - `10.5.1.vmax_ij.txt`
  - `10.5.1.theta_ijl.txt`
- Không dùng các file `.vmax_ij.txt` và `.theta_ijl.txt` làm instance đầu vào trực tiếp.
- Nếu thấy `CPLEX Error 1001: Out of memory`, giảm `--workers`, giảm `--cplex-treememory-mb`, hoặc giữ `--cplex-nodefile 3`.
- Nếu thấy bản promotional giới hạn 1000 biến/ràng buộc, kiểm tra lại đường dẫn `CPLEX_STUDIO_PY39` và `CPLEX_STUDIO_BIN`.
