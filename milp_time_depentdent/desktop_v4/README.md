# Chạy tiếp MILP trên máy bàn

Bản bàn giao ngày 13/12/2026 gồm 216 lượt, 108 lượt đã hoàn thành trên Mac và 108 lượt cần chạy trên máy bàn. Không còn hàng đợi chạy trên Mac.

| Số khách | Đã xong | Còn lại |
|---|---:|---:|
| 6 | 36 | 36 |
| 10 | 0 | 72 |
| 12 | 72 | 0 |

## Chạy trên Windows

Trong terminal của môi trường Python có CPLEX đầy đủ, đứng ở thư mục milp_time_depentdent/desktop_v4 của nhánh milp-v4-desktop-600s và chạy lần lượt.

```powershell
python resume.py --status
python resume.py --check
python resume.py
```

Lệnh đầu kiểm tra SHA-256, giải nén snapshot.zip và liệt kê các lượt thiếu trong pending.txt. Lệnh thứ hai giải thử mô hình 1.001 biến để kiểm tra runtime. Lệnh cuối chạy phần còn thiếu. Dùng đúng Python có CPLEX trên máy bàn, không nhất thiết là Python mặc định. Trên Mac đợt đầu dùng Python 3.10, CPLEX Studio 22.1.1.0 và docplex 2.25.236. Nếu Python đã có CPLEX đầy đủ nhưng thiếu docplex, có thể cài riêng bằng lệnh sau.

```powershell
python -m pip install docplex==2.25.236
```

Không đưa bộ cài hay license lên Git. Nếu bước kiểm tra báo giới hạn kích thước, hãy kiểm tra lại Python có dùng đúng bản đầy đủ của CPLEX Studio không. Không cần biên dịch C++ để chạy tiếp vì đã có các tuyến khởi tạo v4.

## Phương pháp

- V1 dùng CPLEX + VI1.
- V2 thêm MIP Start từ generate_initial_solution_v3 của v4, seed 42, trước khi tìm kiếm tabu.
- V3 dùng cùng MIP Start như V2 và đủ VI1, VI2, VI3. VI2 và VI3 được áp dụng riêng cho từng phương tiện.
- Mỗi lượt dùng 600 giây cho CPLEX, 1 luồng, tắt probing, seed 42, WorkMem 512 MB. Mặc định chạy đồng thời tối đa 5 lượt. Có thể giảm bằng python resume.py --workers 2. Tham số truck và drone ở config.json. Vận tốc cuối cùng giữ nguyên sau khi qua mốc 12 giờ.

## Kết quả

Mỗi lượt ghi riêng results/*.log và results/*.json. Chỉ lượt có JSON hoàn chỉnh mới được bỏ qua. Nếu gián đoạn, chờ các tiến trình cũ dừng rồi chạy lại python resume.py trong cùng thư mục. Không chạy hai bản resume.py cùng lúc. Đóng runs.csv trong Excel trước khi chạy. Lượt dở sẽ chạy lại từ đầu. Dùng --status khi cần xuất lại báo cáo.

Khi xong, runs.csv phải có 216 dòng dữ liệu và pending.txt trống. LB_s lấy trực tiếp từ CPLEX best bound ngay cả khi chưa tìm thấy nghiệm nguyên. Khi đó UB và gap để trống. Gap_fraction là tỷ lệ. Dữ liệu đã có từ Mac nằm trong snapshot.zip. Khi chuyển lại kết quả, giữ cả thư mục results cùng runs.csv. Các kết quả mới được bỏ qua bởi .gitignore.
