# Nghiên cứu thiết kế runner wsx tuần tự

**Ngày** 2026-12-04 · [Đặc tả](spec.md) · [Kiến trúc 002](../002-wsx-architecture-baseline/architecture.md)

## CLI Python và workflow Spec Kit

- **Quyết định** — Dùng Python 3.12, `argparse`, `sqlite3`, Git và PyYAML. Adapter đọc workflow SDD hiện có bằng loader an toàn rồi kiểm tra schema, mã bước duy nhất, thứ tự khai báo, tham chiếu đầu vào, vai trò, gate và các biểu thức được hỗ trợ. Adapter bổ sung hồ sơ đầu ra và gate kỹ thuật từ cấu hình tin cậy. Runner lưu bản khai báo đã giải quyết khi tạo lượt.
- **Lý do** — Repo có script Python lẫn PowerShell và đã cài skill Spec Kit cho Codex. YAML giữ thứ tự hai điểm duyệt. Một CLI Python cho phép kiểm thử lõi điều phối, lưu trữ và phục hồi trên Linux và Windows. Môi trường chạy thật tham chiếu là Linux với bộ giám sát có quyền riêng. [Workflow SDD](../../.specify/workflows/speckit/workflow.yml) · [Tích hợp Codex](../../.specify/integrations/codex.manifest.json) · [PyYAML](https://pyyaml.org/wiki/PyYAMLDocumentation)
- **Phương án đã xét** — PowerShell thuận tiện trên máy hiện tại nhưng tích hợp lưu trữ giao dịch và bộ kiểm thử đa nền tảng cần thêm lớp phụ thuộc. Gọi toàn bộ workflow bằng một lệnh sẽ giao cả vòng đời và hai điểm duyệt cho quy trình bên ngoài.

## Tiến trình, định danh và quyền

- **Quyết định** — Adapter chuyển một yêu cầu bước đến bộ giám sát tin cậy. Hồ sơ Codex dùng `codex exec --json` trong worktree của tác vụ, với cấu hình không duyệt nâng quyền và quyền ghi giới hạn theo bước. Bộ giám sát giữ nhật ký và ánh xạ bền vững từ mã thao tác đến job, mã phiên và trạng thái, kể cả khi tiến trình wsx dừng. Gate và kho bằng chứng nằm ngoài worktree. Tiến trình chạy kiểm tra mã của tác vụ dùng vùng cách ly riêng, đọc snapshot bất biến và gửi kết quả về tiến trình gate tin cậy.
- **Lý do** — Sự kiện Codex cho phép lấy mã phiên và theo dõi tiến độ. Khả năng nối theo dõi job cũ cần bản ghi của bộ giám sát. Cô lập ở cấp hệ điều hành bảo vệ gate, quyết định và thông tin phê duyệt ngay cả khi một kiểm tra chạy mã từ tác vụ. CLI Codex cục bộ có `--json`, `--sandbox` và `--cd`. [Codex non-interactive mode](https://learn.chatgpt.com/docs/non-interactive-mode#make-output-machine-readable) · [Git worktree](https://git-scm.com/docs/git-worktree)
- **Phương án đã xét** — Nối bằng PID hoặc `codex exec resume` có thể gắn nhầm tiến trình hoặc khởi động lượt tương tác mới. Một vùng ghi chung cho agent và gate vi phạm hiến chương. Hồ sơ Windows chạy thật cần thiết kế và kiểm chứng quyền tương ứng.

## Thời gian, chi phí và giới hạn thử lại

- **Quyết định** — Dùng đồng hồ đơn điệu cho từng khoảng điều phối và ghi thời gian tại checkpoint, kể cả lúc chờ. Bộ giám sát cung cấp bằng chứng biên của khoảng hoạt động khi khôi phục sau gián đoạn đột ngột. Nếu phần thời gian cần đối chiếu vẫn chưa xác minh được, runner bàn giao. Tính chi phí bằng đơn vị nguyên từ sổ mức dùng có thẩm quyền, theo từng lần thử. Trước khi mở phiên, yêu cầu theo dõi chi phí trong lúc chạy với cơ chế giới hạn tiêu thụ, hoặc yêu cầu cam kết trần chi phí của phiên từ môi trường thực thi trong phần ngân sách còn lại.
- **Lý do** — Chi phí của phiên vẫn tích lũy khi runner gián đoạn. Sự kiện token và mã thoát chưa đủ xác nhận chi phí. Tài liệu `codex exec --json` minh họa mức dùng tại sự kiện kết thúc lượt tương tác. Hồ sơ Codex thông thường chỉ mở phiên nếu đã tích hợp và kiểm chứng được năng lực chi phí theo hợp đồng. Runner đối chiếu giới hạn thử lại tại lúc mở phiên thử lại, nên lần thử lại cuối vẫn có thể được chờ và chạy gate trong giới hạn thời gian và chi phí. [Python monotonic clock](https://docs.python.org/3.12/library/time.html#time.monotonic_ns) · [Codex events](https://learn.chatgpt.com/docs/non-interactive-mode#make-output-machine-readable)
- **Phương án đã xét** — Ước lượng chi phí từ số token hoặc giá cấu hình thiếu số tiền và phạm vi tính phí được xác nhận. Trừ hai mốc thời gian theo lịch khi tiếp tục sẽ tính cả khoảng gián đoạn. Dùng bộ đếm thử lại để chặn cả phiên đã mở sẽ làm sai quy tắc nghiệm thu.

## Lưu trữ, khóa và đối chiếu tác động ngoài cơ sở dữ liệu

- **Quyết định** — Dùng SQLite trên ổ cục bộ với rollback journal, `synchronous=EXTRA`, giao dịch ngắn và khóa hệ điều hành theo mã lượt. Lưu sự kiện, checkpoint và cập nhật mức dùng có liên quan trong cùng giao dịch. Khóa giữ xuyên suốt các lời gọi có tác động ngoài cơ sở dữ liệu. Runner ghi ý định và mã thao tác trước khi yêu cầu mở phiên hoặc chạy gate rồi xác minh biên nhận theo mã đó khi khôi phục.
- **Lý do** — Giao dịch tránh ghi một phần trạng thái. Khóa tự được hệ điều hành giải phóng khi tiến trình thoát. Biên nhận bền vững giúp phân biệt thao tác đã xảy ra với thao tác chưa xác minh khi lỗi phát sinh giữa lời gọi và lần ghi tiếp theo. Yêu cầu duyệt chỉ ghi hộp yêu cầu trong giao dịch ngắn. Trình điều phối đang giữ khóa xác minh lại và áp dụng quyết định. [SQLite transactions](https://www.sqlite.org/lang_transaction.html) · [SQLite synchronous](https://www.sqlite.org/pragma.html#pragma_synchronous) · [Windows LockFileEx](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-lockfileex)
- **Phương án đã xét** — Tệp JSON rời cần tự bảo đảm cập nhật nhất quán giữa nhiều bản ghi. Khóa bằng tệp chứa PID có thể mắc lại sau lỗi. WAL tăng thêm yêu cầu vận hành và phiên bản trong thử nghiệm tuần tự.

## Phiên bản duyệt, căn cứ gate và lỗi lặp

- **Quyết định** — Dùng SHA-256 trên manifest đường dẫn và nội dung bất biến để định danh phiên bản duyệt. Người phụ trách ký nội dung quyết định bằng OpenSSH, với danh sách khóa và danh tính được cấu hình bên ngoài worktree. Gate tạo bằng chứng trong kho do runner kiểm soát. Runner so sánh từng byte của đoạn lỗi do gate chọn với các đoạn trước ở cùng lượt, bước và gate. Bản chẩn đoán rút gọn dùng cho phiên thử lại giữ tham chiếu đến bản gốc.
- **Lý do** — Chữ ký xác nhận quyền của người phụ trách và liên kết quyết định với đúng điểm duyệt, phiên bản hoặc bàn giao. Biên nhận gate liên kết nội dung đã kiểm tra với đúng output và lần thử. So sánh nguyên văn giữ cả timestamp, mã phiên và ký tự xuống dòng. [OpenSSH ssh-keygen](https://man.openbsd.org/ssh-keygen) · [Các câu trả lời làm rõ](spec.md#clarifications)
- **Phương án đã xét** — Tên người duyệt do người gửi tự khai không chứng minh danh tính. Thời điểm sửa tệp không xác định chính xác nội dung và phạm vi duyệt. Chuẩn hóa đoạn lỗi làm thay đổi điều kiện nhận diện lỗi lặp.

## Cấp đầu vào đã duyệt cho Spec Kit

- **Quyết định** — Bộ giám sát chuẩn bị vùng làm việc riêng cho từng lần thử. Hồ sơ Linux dùng mount namespace, tức không gian điểm gắn riêng cho tiến trình, để gắn bản sao từ kho snapshot của runner ở chế độ chỉ đọc tại đúng đường dẫn mà Spec Kit dùng. Phiên lập kế hoạch đọc đặc tả đã duyệt. Phiên tạo danh sách công việc đọc đặc tả và toàn bộ bộ kế hoạch đã duyệt, gồm đúng tập hợp hợp đồng trong manifest. Tạo vùng ghi riêng cho đầu ra của bước. Xác minh hash, tập hợp tệp và chế độ chỉ đọc trước khi mở phiên. [Tài liệu mount namespace của Linux](https://man7.org/linux/man-pages/man7/mount_namespaces.7.html) · [Tài liệu mount của util-linux](https://man7.org/linux/man-pages/man8/mount.8.html#DESCRIPTION)
- **Lý do** — Script Spec Kit đọc `spec.md` và các tệp kế hoạch theo đường dẫn quy ước trong thư mục feature. Bản gắn lấy từ kho bảo vệ, với các đường dẫn ghi khác vào cùng nguồn được loại khỏi phiên. [Mã phân giải đường dẫn của Spec Kit](../../.specify/scripts/python/common.py)
- **Phương án đã xét** — Chỉ so hash bản làm việc trước khi mở phiên vẫn có khoảng thời gian để tệp thay đổi. Đính kèm bản đã duyệt trong lời nhắc vẫn để script đọc tệp ở đường dẫn mặc định.

## Gate cho bản sửa đổi và phiên treo

- **Quyết định** — Lưu loại lần kiểm tra là đầu ra phiên hay ứng viên sửa đổi. Khi nhận ứng viên đã xác minh nguồn và phạm vi, thu hồi quyền duyệt hiện tại cùng lúc ghi ý định gate. Bản sửa đổi trượt gate quay về bước duyệt với đích nộp bản mới, còn bản đạt có điểm duyệt mới. Với phiên treo đã dừng an toàn, gate kết luận trượt khi có bằng chứng đầu ra bắt buộc bị thiếu và kết luận chưa xác minh khi không thể xác định tình trạng đầu ra.
- **Lý do** — Hai loại lần kiểm tra có quy tắc xử lý khác nhau khi gate trượt. Định danh riêng gắn kết quả với đúng ứng viên hoặc lần thử, kể cả sau khi khôi phục từ checkpoint. [FR-012 và FR-013](spec.md#yêu-cầu-chức-năng)
- **Phương án đã xét** — Dùng chung nhánh thử lại của phiên cho bản sửa đổi sẽ mở phiên AI ngoài luồng duyệt. Suy từ trạng thái treo rằng đầu ra bị thiếu sẽ biến bằng chứng chưa đủ thành kết luận trượt.

## Chặn xóa trong vùng ghi

- **Quyết định** — Hồ sơ Linux tham chiếu áp dụng Landlock ABI 3 trở lên cho agent và tiến trình con trước khi chạy. Trong vùng được giao, cấp quyền tạo và sửa tệp tại chỗ, giữ quyền xóa và đổi tên ngoài phạm vi cấp phép. Có thể cấp thư mục tạm riêng để công cụ dọn tệp tạm mà không thể chuyển tệp qua ranh giới vào vùng được bảo vệ. Runner kiểm tra năng lực cách ly trước khi mở phiên. [Quyền hệ thống tệp của Landlock](https://docs.kernel.org/userspace-api/landlock.html#filesystem-flags)
- **Lý do** — Kernel chặn thao tác xóa hoặc thay thế bằng đổi tên ngay cả khi agent có quyền sửa nội dung tệp. Công cụ dùng đổi tên tệp tạm để cập nhật tệp đã có cần dùng cách ghi tại chỗ trong vùng này.
- **Phương án đã xét** — Kiểm tra bản thay đổi bằng Git sau phiên phát hiện việc xóa sau khi nó xảy ra. Gắn toàn bộ vùng ở chế độ chỉ đọc cũng chặn các chỉnh sửa được giao.

## Xác nhận thiết kế và thử nghiệm thực tế

- **Quyết định** — Dùng bộ giám sát mô phỏng có nhật ký bền vững, đồng hồ và chi phí điều khiển được cho các ca nghiệm thu tự động. Chạy thêm ca cách ly Linux với tiến trình quyền thấp và gate thật trên fixture. Khi dùng tác vụ thực tế, áp dụng quyết định của người phụ trách theo kiến trúc 002 và xác minh hồ sơ thực thi, bộ đếm chi phí, quyền và bằng chứng theo phiên.
- **Lý do** — Fixture tạo lại được từng biên gián đoạn, quyết định duyệt, lỗi gate hoặc ngân sách. Kiểm thử cách ly đo quyền ở cấp hệ điều hành. Hồ sơ thực tế cần bằng chứng vận hành và quyết định riêng. [Điều kiện thử nghiệm](../002-wsx-architecture-baseline/architecture.md#điều-kiện-xem-xét-thử-nghiệm)
- **Phương án đã xét** — Dùng phiên AI thật cho mọi ca khiến nghiệm thu khó tái lập và phụ thuộc chi phí thực. Dùng toàn bộ mô phỏng sẽ thiếu bằng chứng về quyền truy cập của tiến trình.
