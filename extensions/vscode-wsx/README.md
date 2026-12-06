# wsx cho VS Code

## Cài đặt

Nếu chưa cài extension, mở **Extensions → Install from VSIX...** và chọn gói `extensions/vscode-wsx/dist/vscode-wsx.vsix`. Git và OpenSSH cần có trong `PATH` của VS Code.

Mở **wsx → Cài đặt → Thiết lập wsx** lần đầu cho workspace trên host hiện tại. Khi mở lại workspace, extension dùng kết nối đã lưu. Dùng **Kiểm tra kết nối** để kiểm tra lại. Chọn **Đổi thiết lập wsx** khi cần đổi host, CLI, chế độ hoặc kho trạng thái.

### Ví dụ thiết lập chế độ mẫu trên Windows

Tạo fixture mẫu trên host của VS Code, cấu hình hàng chờ và chạy `dispatch` trong terminal riêng. Xem lệnh trong mục **Vận hành hàng chờ trên host runner** ở `README.md` tại gốc checkout wsx. Ghi lại đường dẫn đến `task.json` và thư mục `state`. Hai cửa sổ trên cùng host có thể dùng chung hai đường dẫn này.

1. Trong VS Code, dùng **File → Open Folder...** để mở thư mục gốc của repo `master_runner`. Ví dụ trong hướng dẫn này dùng `D:\my_owner_workspace\master_runner`. Nếu VS Code hỏi **Workspace Trust**, xác nhận khi bạn tin cậy bản mã nguồn vừa mở.
2. Mở **wsx → Cài đặt → Thiết lập wsx**, chọn workspace `master_runner`, rồi chọn **mẫu**.
3. Ở bước **Chọn Python 3.12 trở lên**, chọn `D:\my_owner_workspace\master_runner\.venv\Scripts\python.exe`. Nếu chưa có tệp này, chọn tệp `python.exe` của bản Python 3.12 trở lên đã cài trên máy.
4. Ở bước **Chọn checkout wsx tin cậy đã có fixture**, chọn lại thư mục `D:\my_owner_workspace\master_runner`. **Checkout** là thư mục chứa bản mã nguồn `wsx` trên máy. **Fixture** là mã chuẩn bị dữ liệu mẫu, có sẵn tại `tests/fixtures/wsx_demo.py`. Bạn có thể chạy thử ngay cả khi chưa tạo feature.
5. Chọn **Kết nối bản có sẵn**, rồi chọn `D:\my_owner_workspace\master_runner\.venv\Scripts\wsx.exe`. Nếu chưa có `wsx.exe`, chọn **Cài từ checkout** để extension cài vào môi trường Python riêng.
6. Chọn `task.json` của fixture và thư mục `state` tương ứng. Kiểm tra host, chương trình thực thi và các đường dẫn trước khi bấm **Xác nhận**.

## Vận hành

Chọn **Chạy mẫu → Khởi chạy** nếu đang dùng kết nối mẫu. Với kết nối thật, chọn **Khởi chạy tác vụ** và mở tệp tác vụ JSON. Khi runner tiếp nhận, bảng mở lượt theo mã đã lưu. Nếu báo **Điều phối chưa sẵn sàng**, yêu cầu hợp lệ vẫn được lưu. Kiểm tra hoặc khởi động lại `dispatch` trên host rồi theo dõi cùng mã. Khi hết slot, bảng hiển thị **Chờ khởi chạy** và lý do chờ.

- Mở các giai đoạn và bước dưới lượt để xem trạng thái, bước hiện hành, số lần thử AI và kết quả kiểm tra. Với bản sửa, xem cả bước AI nguồn và kết luận kiểm tra.
- Dùng **Xem bản duyệt** ở đích hiện hành hoặc **Xem chi tiết bàn giao** để đến nội dung cần xử lý. **Tiếp tục lượt** xuất hiện khi runner xác nhận đủ điều kiện. Xem **Chẩn đoán** hoặc hướng dẫn CLI khi cần bổ sung chứng cứ phục hồi.
- Khi bảng báo dữ liệu cũ, xem giờ xác nhận cuối và chọn **Làm mới**. Các thao tác cần đích hiện hành chỉ mở lại sau khi runner xác minh được đích.

### Danh mục spec và kế hoạch thực thi

1. Mở đúng repo chứa spec trong VS Code. Dùng **Vận hành → Danh mục spec và tác vụ** để tạo mục, gắn tệp tác vụ trong repo hoặc tìm theo tên và mã. Đối chiếu repo, host, mã spec và mã lượt khi nhiều mục trùng tên. Mục đã lưu trữ có thể mở qua bộ lọc để khôi phục. Runner báo mã lượt đang chặn nếu một mục còn công việc chưa kết thúc.
2. Chọn tác vụ rồi **Mở kế hoạch thực thi**. Kiểm tra nguồn, đích, thứ tự bước, điểm duyệt và giới hạn trước khi chọn **Xác nhận kế hoạch**. Chọn **Chạy theo kế hoạch đã xác nhận** để gửi đúng cặp spec và tác vụ. Khi đầu vào hoặc đích thay đổi, đọc điều kiện chặn và lập lại kế hoạch.
3. Trong chi tiết lượt, chọn **Mở sơ đồ vòng lặp**. Dùng bàn phím để mở bước, gate, quyết định hoặc bằng chứng được phép xem. Tại điểm duyệt, mở bản hiện hành để đối chiếu phiên bản. Bản cũ còn snapshot mở được từ lịch sử.

### Dừng và tiếp tục theo mã lượt

1. Trong **Vận hành**, chọn **Dừng** bên cạnh mã lượt. **Đang dừng** cho biết runner còn đối chiếu phiên, gate hoặc đầu ra. **Đã dừng** kèm mốc xác minh cho biết đã có thể tiếp tục.
2. Chọn **Tiếp tục** bên cạnh cùng mã. Theo dõi lý do chờ slot hoặc mở bản duyệt hiện hành. Nếu lượt bàn giao, mở chi tiết bàn giao để xem lý do và bằng chứng cần bổ sung.
3. Khi mất phản hồi, bảng lưu yêu cầu theo đúng kết nối và đích. Mở lại đúng workspace và lượt để bảng đối chiếu yêu cầu với runner. Nếu phiên bản đã đổi, chọn **Làm mới** trước khi thực hiện thao tác mới.

### Duyệt và tiếp tục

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

### Dùng feature đã có

- **Nếu feature đã có mã lượt wsx**, mở từ **Lịch sử vận hành**. Chọn **Tiếp tục lượt** khi runner xác nhận có thể tiếp tục.
- **Nếu đã có `spec.md` trong commit cơ sở**, đăng ký nguồn có sẵn trong danh mục rồi gắn tác vụ. Bản xem trước hiển thị nguồn đã chốt, đích trong worktree và bước kiểm tra đặc tả nhập.

Khi thiết lập chế độ **thật** bằng bộ wheel nội bộ, chọn **Cài từ bộ wheel** và đặt wheel phụ thuộc cùng thư mục với wheel `wsx`. Chế độ **thật** qua hàng chờ cần hồ sơ thực thi đã đăng ký và pilot v2 có chữ ký. Xem cách chuẩn bị `codex-linux` trong `specs/003-wsx-sequential-runner/quickstart.md` và mục **Phê duyệt tác vụ thật qua hàng chờ** trong `README.md` tại gốc checkout.

## Lịch sử vận hành

- Danh sách hiển thị các lượt đã mở trong workspace trên host hiện tại, kèm mã và đường dẫn kho trạng thái để phân biệt các lượt trùng tên. Danh sách vẫn truy cập được khi đang theo dõi một lượt.
- Chọn một mục để mở lại đúng mã và kho trong **Vận hành**. Với lượt chưa có trong danh sách, dùng **Mở lượt theo mã** để tra trong kho của kết nối đang dùng. Dùng **Sao chép mã lượt** trong chi tiết để lưu mã gốc.
- Trong chi tiết lượt, mở các bước để xem lần thử, kết quả gate, quyết định duyệt và bản duyệt cũ nếu còn snapshot. Bản duyệt lịch sử mở ở chế độ chỉ xem.

## Tương thích CLI

- Với CLI có `progress`, bảng hiển thị cây và lịch sử theo dữ liệu runner. Khi đọc lỗi, bảng giữ bản đã xác nhận và báo dữ liệu cũ.
- Dùng CLI 006 để quản lý danh mục, chạy kế hoạch đã xác nhận và dừng hoặc tiếp tục theo lượt. Khi kho báo `migration_required`, xem mục **Nâng cấp kho 003–005 lên schema 2** trong `README.md` ở gốc checkout wsx.
- Với CLI chỉ có `status`, dùng bảng để mở theo mã và theo dõi thông tin có thể xác minh. Nếu CLI có `review-snapshot`, mở bản duyệt từ bảng và ký qua CLI. Với bản 003 thiếu `review-snapshot`, dùng luồng duyệt CLI theo `specs/003-wsx-sequential-runner/contracts/cli.md` trong checkout.
- Khi bảng báo **Cập nhật CLI để gửi lượt qua hàng chờ**, kết nối bản hỗ trợ `enqueue` và cấu hình kho trên host.
