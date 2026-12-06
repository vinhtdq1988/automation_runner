# Kế hoạch triển khai 005 – Điều hướng và tiến trình workflow trong extension wsx

**Nhánh Git** `master` | **Feature Spec Kit** `005-wsx-workflow-navigation` | **Ngày** 2026-12-05 | **Đầu vào** [Đặc tả 005](spec.md)

## Tóm tắt

Mở rộng bảng wsx để đưa người vận hành tới hành động phù hợp và hiển thị lịch sử theo lượt, giai đoạn và bước. Runner cấp mã đọc được, tách worktree và tự khởi chạy các lượt đã tiếp nhận khi có chỗ. Extension dùng CLI để nhận mã và đọc bản tiến trình có phiên bản. Runner tiếp tục xác minh gate, chữ ký và giới hạn cho từng lượt.

## Bối cảnh kỹ thuật

| Mục | Lựa chọn |
| --- | --- |
| Ngôn ngữ | Python ≥ 3.12 cho runner, TypeScript cho extension, Node ≥ 20 và VS Code Desktop ≥ 1.95 theo manifest hiện hành. |
| Thành phần chính | `sqlite3`, PyYAML, Git, OpenSSH, VS Code Extension API và hành vi adapter Spec Kit hiện có. Tiến trình điều phối và worker chạy dưới tài khoản host của runner. |
| Lưu trữ | SQLite theo thư mục trạng thái, kho bằng chứng và snapshot hiện có, worktree Git theo lượt, danh sách gần đây trong `workspaceState`. |
| Kiểm tra | pytest, `npm run check`, `npm test`, `npm run test:host`, VSIX và nghiệm thu từ hai cửa sổ. |
| Nền tảng | VS Code Desktop chạy mẫu trên Windows. Chế độ thật dùng host và hồ sơ thực thi đã đăng ký, với `codex-linux` hiện có. Hồ sơ Windows thật cần đạt các điều kiện của 004 trước khi dùng. |
| Loại dự án | CLI Python và extension VS Code đã có trong cùng repo. |
| Mục tiêu hiệu năng | Khi bảng mở và kết nối bình thường, thay đổi xuất hiện trong 5 giây kể từ lúc đọc được. Bản đọc có giới hạn thời gian và phản hồi độc lập khi đổi lựa chọn. |
| Ràng buộc | Một trần phiên AI cho cùng thư mục trạng thái và một worktree độc quyền cho mỗi lượt mới. Từ chối hạ trần xuống dưới số slot đang giữ trong cùng cơ chế giao dịch dùng để cấp slot. Duy trì mức quyền, thời gian, thử lại và chi phí của 003/004. |
| Phạm vi | Ba giai đoạn, sáu bước, các vòng thử lại AI, kiểm tra lại gate và sửa bản duyệt. Workflow và mô hình phụ thuộc giữ phạm vi 003. |

## Kiểm tra hiến chương

Đã đối chiếu trước khi nghiên cứu và sau khi thiết kế hợp đồng Phase 1. Các nguyên tắc đạt ở mức thiết kế. Các phép thử tương ứng nằm trong [hướng dẫn nghiệm thu](quickstart.md).

| Nguyên tắc | Cách đáp ứng |
| --- | --- |
| I. Runner điều phối workflow | Tiến trình điều phối tiếp nhận và xếp lịch. Runner giữ quyền chuyển bước, xác minh biên nhận, chạy gate, thử lại và bàn giao. |
| II. Tích hợp kit qua adapter | Runner dùng khai báo workflow có thứ tự do adapter lưu. Bảng ánh xạ sáu bước của Spec Kit sang ba giai đoạn bằng mã bước. |
| III. Tiếp tục từ trạng thái đã lưu | Yêu cầu, mã lượt, ý định Git, slot, checkpoint, lịch sử và quyết định đều có căn cứ bền vững để phục hồi. |
| IV. Kiểm soát thực thi tự động | Mỗi worker chạy dưới cấu hình quyền sẵn có. Gate, khóa, pilot và kho trạng thái đặt ngoài vùng agent ghi. Mỗi phiên mở qua cùng kiểm tra giới hạn. Chờ slot chưa tiêu thụ lượt thử. |
| V. Tài liệu tiếng Việt | Tài liệu thiết kế và nhãn nghiệp vụ viết bằng tiếng Việt. |

Mỗi lượt song song có worktree riêng. Kiểm tra hạ trần và giữ slot được tuần tự hóa để số phiên luôn nằm trong `max_sessions`. Các ràng buộc phê duyệt merge, deploy và xóa tiếp tục áp dụng. Phạm vi hiện hành của 003 từ chối đầu vào có `depends_on`. Runner giữ thứ tự gate và duyệt bên trong từng lượt. Thiết kế không cần ngoại lệ hiến chương.

## Cấu trúc dự án

```text
specs/005-wsx-workflow-navigation/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
└── contracts/
    └── workflow-navigation.md

src/wsx/
├── cli.py, config.py, state.py, reviews.py
├── runner.py, recovery.py, run_lock.py
├── scheduler.py                 # dự kiến
├── progress.py                  # dự kiến
└── adapters/speckit.py
extensions/vscode-wsx/
├── src/extension.ts, runs.ts, protocol.ts, reviews.ts, setup.ts
├── package.json
└── tests/
tests/
├── fixtures/wsx_demo.py
└── integration/
```

Giữ SQLite và CLI làm điểm tích hợp chung cho hai cửa sổ. Runner ghép thông tin vòng đời vào bản đọc tiến trình. Extension lưu tham chiếu theo workspace, dựng cây điều hướng và mở snapshot qua giao thức CLI.

## Phase 0 – Nghiên cứu

Đã chốt cơ chế điều phối và đối chiếu slot, chính sách cấp worktree được ký, nguồn lịch sử, phiên bản bản đọc và khả năng tương thích. [Quyết định nghiên cứu](research.md).

## Phase 1 – Thiết kế và hợp đồng

1. Mở rộng kho trạng thái bằng migration giao dịch có phiên bản. Khi chuyển đổi, xác minh các phiên cũ đã kết thúc hoặc được đối chiếu và mang slot sang. Dùng một phiên bản runner hỗ trợ điều phối cho mọi tiến trình ghi khi đã bật tính năng.
2. Tiếp nhận yêu cầu hợp lệ và lưu mã, thứ tự chờ, căn cứ cấp quyền cùng ý định cấp worktree. Worker lấy đúng lượt, kiểm tra lại quyền và tái sử dụng đường dẫn đã xác minh sau gián đoạn. Mọi lần mở phiên phải giữ được slot cùng giao dịch tạo ý định. Khi thiếu slot, runner lưu trạng thái chờ tại bước hiện tại và tiếp tục khi đủ điều kiện.
3. Cung cấp bản đọc tiến trình nhất quán. Dùng sự kiện và biên nhận đã lưu để gắn lần thử, gate và bản duyệt vào đúng bước. Hỗ trợ mở phiên bản lịch sử từ snapshot đã xác minh.
4. Cho phép lưu yêu cầu khi tiến trình điều phối đang dừng. Dùng tín hiệu định kỳ của `dispatch` ở cấp kho để bảng nêu khi chưa xác nhận điều phối sẵn sàng và hướng dẫn khôi phục trên host. Khi worker đã kích hoạt phải chờ slot ở một bước AI, worker giữ khóa lượt và kiểm tra lại slot cùng các giới hạn. Sau gián đoạn, điều phối phục hồi cùng lượt và bước qua cơ chế đối chiếu hiện có.
5. Với US1, cung cấp bản đọc tiến trình gồm trạng thái cấp lượt, bước hiện hành, đích duyệt và bàn giao. Bảng điều hướng tới thông tin bước hiện hành từ dữ liệu cấp lượt. US2 bổ sung ánh xạ, giải mã và hiển thị đủ cây bước kèm trạng thái từng bước. US3 bổ sung lịch sử. Chặn thao tác với đích cũ khi dữ liệu mất kết nối hoặc vừa đổi lượt.
6. Cho phép hai cửa sổ kết nối cùng fixture mẫu. Fixture dùng cấu hình hiệu lực đã xác minh cho worktree riêng của mỗi lượt và hỗ trợ thời lượng phiên cấu hình được để quan sát đồng thời.
7. Nghiệm thu làm mới và phục hồi, luồng hai cửa sổ, giới hạn phiên, lịch sử và dữ liệu cũ theo SC-001 đến SC-005.

[Mô hình dữ liệu](data-model.md) · [Hợp đồng CLI và bảng VS Code](contracts/workflow-navigation.md) · [Hướng dẫn nghiệm thu](quickstart.md)
