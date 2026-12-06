# wsx cho VS Code

## Chạy mẫu trên Windows

Nếu chưa cài extension, mở **Extensions → Install from VSIX...** và chọn gói `extensions/vscode-wsx/dist/vscode-wsx.vsix`. Git và OpenSSH cần có trong `PATH` của VS Code.

Trước khi mở bảng, tạo fixture mẫu trên host của VS Code, cấu hình hàng chờ và chạy `dispatch` trong terminal riêng. Xem lệnh trong mục **Vận hành hàng chờ trên host runner** ở `README.md` tại gốc checkout wsx. Ghi lại đường dẫn đến `task.json` và thư mục `state`. Hai cửa sổ trên cùng host có thể dùng chung hai đường dẫn này.

1. Trong VS Code, dùng **File → Open Folder...** để mở thư mục gốc của repo `master_runner`. Ví dụ trong hướng dẫn này dùng `D:\my_owner_workspace\master_runner`. Nếu VS Code hỏi **Workspace Trust**, xác nhận khi bạn tin cậy bản mã nguồn vừa mở.
2. Mở bảng **wsx → Thiết lập wsx**, chọn workspace `master_runner`, rồi chọn **mẫu**.
3. Ở bước **Chọn Python 3.12 trở lên**, chọn `D:\my_owner_workspace\master_runner\.venv\Scripts\python.exe`. Nếu chưa có tệp này, chọn tệp `python.exe` của bản Python 3.12 trở lên đã cài trên máy.
4. Ở bước **Chọn checkout wsx tin cậy đã có fixture**, chọn lại thư mục `D:\my_owner_workspace\master_runner`. **Checkout** là thư mục chứa bản mã nguồn `wsx` trên máy. **Fixture** là mã chuẩn bị dữ liệu mẫu, có sẵn tại `tests/fixtures/wsx_demo.py`. Bạn có thể chạy thử ngay cả khi chưa tạo feature.
5. Chọn **Kết nối bản có sẵn**, rồi chọn `D:\my_owner_workspace\master_runner\.venv\Scripts\wsx.exe`. Nếu chưa có `wsx.exe`, chọn **Cài từ checkout** để extension cài vào môi trường Python riêng.
6. Chọn `task.json` của fixture và thư mục `state` tương ứng. Kiểm tra host, chương trình thực thi và các đường dẫn trước khi bấm **Xác nhận**.
7. Chọn **Chạy mẫu → Khởi chạy**. Bảng mở theo mã đã lưu. Nếu báo **Điều phối chưa sẵn sàng**, yêu cầu hợp lệ vẫn được lưu. Kiểm tra hoặc khởi động lại `dispatch` trên host rồi theo dõi cùng mã. Khi hết slot, bảng hiển thị **Chờ khởi chạy** và lý do chờ.

## Theo dõi từ cây tiến trình

- Mở các giai đoạn và bước dưới lượt để xem trạng thái, bước hiện hành, số lần thử AI và kết quả kiểm tra. Với bản sửa, xem cả bước AI nguồn và kết luận kiểm tra. Mở bản cũ từ mục lịch sử nếu còn snapshot. Tệp lịch sử mở ở chế độ chỉ xem.
- Dùng **Xem bản duyệt** ở đích hiện hành hoặc **Xem chi tiết bàn giao** để đến nội dung cần xử lý. **Tiếp tục lượt** xuất hiện khi runner xác nhận đủ điều kiện. Xem **Chẩn đoán** hoặc hướng dẫn CLI khi cần bổ sung chứng cứ phục hồi.
- Dùng **Về danh sách lượt** để chọn lượt gần đây, **Mở lượt theo mã** để nhập mã gốc, hoặc **Sao chép mã lượt** trong chi tiết. Bảng khôi phục lựa chọn và danh sách gần đây trong workspace sau khi xác minh kết nối.
- Khi bảng báo dữ liệu cũ, xem giờ xác nhận cuối và chọn **Làm mới**. Các thao tác cần đích hiện hành chỉ mở lại sau khi runner xác minh được đích.

## Duyệt và tiếp tục

1. Tại `review-spec` hoặc `review-plan`, chọn **Xem bản duyệt** để mở tệp từ snapshot. Bản wsx đời 003 hỗ trợ theo dõi nhưng cần dùng CLI để duyệt.
2. Với lượt mẫu, dùng `owner_key` trong thư mục gốc fixture đã chuẩn bị, cùng cấp với `task.json` và `state`.

   Chọn **Xuất yêu cầu ký**, chọn **Duyệt** nếu đồng ý với bản đang xem và lưu `review-spec.json` ngay trong thư mục chứa `owner_key`. Ở bước `review-plan`, dùng tên `review-plan.json`. Mở PowerShell và thay đường dẫn trong dòng `Set-Location` bằng thư mục của lượt bạn đang xem.

   ```powershell
   Set-Location -LiteralPath '<thư-mục-chứa-owner_key>'
   ssh-keygen -Y sign -n wsx-control -f '.\owner_key' '.\review-spec.json'
   ```

   Nếu đã lưu JSON ở thư mục khác, dùng đường dẫn đầy đủ của tệp đó thay cho `.\review-spec.json`. Với lượt thật, dùng đường dẫn đến khóa của người phụ trách đã đăng ký trong hồ sơ thực thi.

3. Chọn **Nộp chữ ký**, chọn yêu cầu vừa xuất, rồi chọn `review-spec.json.sig` trong cùng thư mục với `review-spec.json`. Kiểm tra thông báo **Đã áp dụng** trên bảng. Nếu đích đổi, mở lại bản duyệt trước khi xuất yêu cầu mới.
4. Nếu `dispatch` đã dừng, kiểm tra và khởi động lại trên host để phục hồi hàng chờ. Khi bảng báo lượt bận, theo dõi tiến trình đang giữ khóa.
5. Khi mất kết nối, đối chiếu giờ đọc thành công cuối cùng và chọn **Làm mới**. Đọc **Chẩn đoán** và chi tiết **Bàn giao** để biết thông tin xử lý. Với `revise` hoặc `resume-evidence`, xem hợp đồng CLI tại `specs/003-wsx-sequential-runner/contracts/cli.md` trong checkout.

## Dùng feature đã có

- **Nếu feature đã có mã lượt wsx**, chọn **Mở lượt theo mã**, nhập mã lượt và chọn thư mục trạng thái của lượt. Chọn **Tiếp tục lượt** nếu tiến trình điều phối đã dừng.
- **Nếu bạn mới có thư mục feature trong `specs/`**, thiết lập chế độ **thật** rồi chọn **Khởi chạy tác vụ**. Chọn tệp tác vụ JSON có `feature_dir` trỏ đến thư mục feature. Lượt mới bắt đầu ở bước `specify`, kể cả khi đã có `spec.md`.

Khi thiết lập chế độ **thật** bằng bộ wheel nội bộ, chọn **Cài từ bộ wheel** và đặt wheel phụ thuộc cùng thư mục với wheel `wsx`. Chế độ **thật** qua hàng chờ cần hồ sơ thực thi đã đăng ký và pilot v2 có chữ ký. Xem cách chuẩn bị `codex-linux` trong `specs/003-wsx-sequential-runner/quickstart.md` và mục **Phê duyệt tác vụ thật qua hàng chờ** trong `README.md` tại gốc checkout.

## Tương thích CLI

- Với CLI có `progress`, bảng hiển thị cây và lịch sử theo dữ liệu runner. Khi đọc lỗi, bảng giữ bản đã xác nhận và báo dữ liệu cũ.
- Với CLI chỉ có `status`, dùng bảng để mở theo mã và theo dõi thông tin có thể xác minh. Nếu CLI có `review-snapshot`, mở bản duyệt từ bảng và ký qua CLI. Với bản 003 thiếu `review-snapshot`, dùng luồng duyệt CLI theo `specs/003-wsx-sequential-runner/contracts/cli.md` trong checkout.
- Khi bảng báo **Cập nhật CLI để gửi lượt qua hàng chờ**, kết nối bản hỗ trợ `enqueue` và cấu hình kho trên host.
