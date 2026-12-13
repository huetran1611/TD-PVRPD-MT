# Hướng Dẫn Chạy MILP Edge-Time

Thư mục này dùng để giải các instance truck-drone với vận tốc truck phụ thuộc cạnh và khoảng thời gian, đọc từ các file:

- Instance chính: `instance_time_dependent/*.txt`
- Vận tốc cơ sở theo cạnh: `instance_time_dependent/*.vmax_ij.txt`
- Hệ số thời gian theo cạnh và slot: `instance_time_dependent/*.theta_ijl.txt`
- Tham số drone/cold-chain/truck capacity: `config_edge_sample.json`

Cấu hình mẫu khớp với mặc định C++ v4 cho bộ dữ liệu synthetic. Mỗi khung
tốc độ xe tải dài 3.600 giây và tải tối đa là 70 kg/chuyến. Drone mang tối
đa 2,27 kg/chuyến, có pin 7.200.000 J, độ cao bay 50 m và tốc độ bay ngang,
cất cánh, hạ cánh lần lượt là 31,2928, 15,6464 và 7,8232 m/s. Công suất bay
là `24.2 * tải_kg + 1329` W. Sau khung cuối, xe tải tiếp tục dùng tốc độ của
khung đó. MILP tính miền nội suy đủ dài từ dữ liệu của instance.

Hai batch lưu sẵn trong `result/6` và `result/6cust_2truck_2drone_w4` dùng
khung 1.800 giây. Khi chạy lại theo tham số của các batch đó, hãy thêm
`"slot_seconds": 1800` vào mục `technician` của bản sao cấu hình lưu cùng batch.

Solver chính là:

```powershell
milp_time_depentdent\mssvtde_solver_edge_time.py
```

Runner chạy hàng loạt song song là:

```powershell
milp_time_depentdent\run_parallel_fixed_batch.py
```

## Thí nghiệm MILP với VI1, VI2 và VI3

Chạy từ thư mục `TD-PVRPD-MT`, với Python có CPLEX và DOcplex. V2 cần
`g++` để biên dịch chương trình gọi hàm dựng nghiệm của C++ v4. Nếu mã
C++ nằm ở vị trí khác, dùng `--v4-source` để trỏ đến thư mục chứa
`tabubu_TimeDependent_v4.cpp` và header của nó.

Cả hai phiên bản đọc trực tiếp instance và hai tệp tốc độ đi kèm trong
`milp_time_depentdent/instance_time_dependent`. Số xe tải và drone lấy từ
`MILP.xlsx` và được truyền vào khi chạy. Mỗi cấu hình dùng cùng tệp gốc.

```powershell
python milp_time_depentdent\run_vi_experiment.py --plan
python milp_time_depentdent\run_vi_experiment.py
```

- V1 lấy các tuyến trong hai cột `truck_trip` và `drone_trip` của `MILP.xlsx`
  theo khóa instance, số truck và số drone. Có tuyến lưu thì nạp MIP Start và
  giới hạn CPLEX ở 600 giây. Ô tuyến trống thì chạy từ đầu, tối đa 18.000 giây.
- V2 gọi `generate_initial_solution_v3` của C++ v4 với seed 42 trước bước
  tabu search, nạp tuyến vào MILP và giới hạn CPLEX ở 18.000 giây.
- Cả hai dùng VI1, VI2 và VI3. Batch chạy tối đa 5 cấu hình cùng lúc, mỗi
  cấu hình dùng 1 luồng CPLEX. Có thể chọn riêng `--version 1`,
  `--version 2` hoặc giới hạn dữ liệu với `--instance 6.5.1`.

Mỗi lượt ghi JSON và log riêng, đồng thời cập nhật `summary.csv` trong
thư mục kết quả mới. Bốn trường `status`, `solution`, `objective` và
`best_bound` có mặt trong mọi JSON. Nếu CPLEX chưa tìm được nghiệm khả thi,
`solution` và `objective` là `null`. Runner vẫn lấy `best_bound` từ CPLEX
khi có cận, kể cả khi chưa có nghiệm nguyên. Workbook được đọc để lấy tuyến
ban đầu, còn kết quả mới được ghi vào thư mục batch.

### Chạy từ GitHub Actions

- **V1** dùng `.github/workflows/milp-vi.yml` trong `huetran1611/TD-PVRPD-MT`.
  `MILP.xlsx`, mã solver, mã C++ v4 trong `src_v4` và dữ liệu instance nằm
  trên `main` của repo này. Job tổng hợp xuất `milp-summary`.
- **V2** dùng `.github/workflows/milp-v2.yml` trong
  `Phuc-Ly-Hong/Chi_Hue_run`. Job chuẩn bị checkout nhánh `main` công khai
  của `TD-PVRPD-MT`. Các job giải checkout cùng commit đã dùng khi lập kế
  hoạch. Job tổng hợp xuất artifact `milp-v2-summary`.

Cả hai workflow dùng Ubuntu 24.04 và CPLEX Studio 22.2.0 Linux x86-64 từ
Google Drive. Job chuẩn bị kiểm tra SHA-256 và giải mô hình kiểm tra 1.001
biến trước khi lưu runtime vào Actions cache cho các job giải. Nếu giấy
phép IBM yêu cầu API key, đặt secret `CPLEX_STUDIO_KEY` trong repo chạy
workflow tương ứng.

Sau khi mỗi workflow có mặt trên nhánh mặc định của repo tương ứng, chạy
thủ công trong **Actions**. Để trống `customer_count` để dùng các cấu hình
trong `MILP.xlsx`, hoặc nhập `50` để chạy 16 instance 50 khách với hai đội
xe `(1,1)` và `(2,2)`. Trường `instance` lọc theo tên trong tập đã chọn.
V1 đọc MIP Start trong workbook theo đúng khóa cấu hình. Các cấu hình
không có nghiệm lưu chạy từ đầu. Mỗi workflow cho
tối đa 40 job giải song song, một luồng CPLEX mỗi job và giới hạn job 300
phút. V1 có MIP Start giữ giới hạn CPLEX 600 giây. Các lượt dài chạy CPLEX
tối đa 17.700 giây để dành thời gian chuẩn bị và tải kết quả. Kết quả từng
job và bảng `summary.csv` được tải lên tab Artifacts của lần chạy tương ứng.

Cả hai workflow dừng mỗi tiến trình giải MILP khi RAM thực dùng đạt
8.192 MiB (8 GiB, tính chung Python và CPLEX). CPLEX đang tối ưu được yêu
cầu dừng để trả lại nghiệm và cận dưới hiện có. Nếu tiến trình đang dựng
mô hình hoặc không phản hồi kịp, runner dừng tiến trình và vẫn ghi
`memory limit exceeded` vào báo cáo. Báo cáo có thêm giới hạn RAM và
đỉnh RAM quan sát được, tính theo MiB.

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
