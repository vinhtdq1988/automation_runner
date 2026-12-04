# Kế hoạch triển khai runner wsx tuần tự

**Tính năng Spec Kit** `003-wsx-sequential-runner` · **Nhánh Git hiện tại** `master` (chưa có commit) · **Ngày** 2026-12-04 · [Đặc tả](spec.md)

## Tóm tắt

Xây CLI `wsx` điều phối một lượt Spec Kit tuần tự, có bốn phiên AI và hai điểm duyệt của người phụ trách. Runner kiểm tra và cấp bản đã duyệt dưới dạng chỉ đọc cho bước tiếp theo. Bản sửa đổi của người phụ trách phải qua gate trước khi được duyệt. Runner chạy gate ngoài worktree, lưu checkpoint sau mỗi quyết định và đối chiếu phiên, kết quả cùng mức tiêu thụ khi tiếp tục sau gián đoạn. [Nghiên cứu](research.md) · [Kiến trúc 002](../002-wsx-architecture-baseline/architecture.md)

## Bối cảnh kỹ thuật

| Mục | Thiết kế |
| --- | --- |
| Ngôn ngữ và loại dự án | CLI Python 3.12 với `argparse`. |
| Phụ thuộc | Git cho worktree và bản thay đổi, PyYAML đọc khai báo SDD, OpenSSH xác minh chữ ký quyết định. Hồ sơ chạy thật dùng Codex CLI qua bộ giám sát phiên. |
| Lưu trữ | SQLite trên ổ cục bộ, rollback journal và giao dịch ngắn. Khóa hệ điều hành theo lượt. Kho snapshot, nhật ký và bằng chứng có quyền ghi riêng. |
| Kiểm thử | `pytest`, fixture có đồng hồ, chi phí và mốc lỗi xác định; kiểm thử quyền hệ điều hành trên Linux. |
| Nền tảng | Windows và Linux cho CLI với fixture nghiệm thu. Hồ sơ Linux chạy thật dùng Landlock ABI 3 trở lên để giới hạn thao tác trên tệp, bên cạnh cách ly tiến trình và worker gate. |
| Chỉ tiêu | Sáu bước theo thứ tự, bốn kết luận gate và hai quyết định duyệt truy vết được. Không cần thao tác đọc lại để thu tín hiệu kết thúc phiên mẫu. Chỉ một tiến trình có quyền điều phối một lượt khi khôi phục đồng thời. |
| Ràng buộc | Một lượt tuần tự với một adapter Spec Kit. Từ chối tác vụ có `depends_on` trước khi mở phiên. Số thử lại được kiểm tra khi mở phiên thử lại, thời gian và chi phí áp dụng xuyên suốt điều phối. Bàn giao trước khi mở phiên nếu thiếu căn cứ về quyền, chi phí hoặc bản đầu vào đã duyệt. |
| Phạm vi sau 003 | Chạy song song, nhiều kit, điều phối phụ thuộc giữa tác vụ và dashboard theo lộ trình 002. |

## Kiểm tra hiến chương

| Điều khoản | Trước nghiên cứu | Sau thiết kế |
| --- | --- | --- |
| I. Runner điều phối workflow | Đạt. Script giữ quyền chọn bước, chờ, gate và quyết định. | Vòng lặp điều phối đọc trạng thái lưu và khai báo adapter. Mỗi yêu cầu phiên giao đúng một bước, kể cả khi thử lại. |
| II. Tích hợp kit qua adapter | Đạt. Dùng workflow SDD và hợp đồng kiến trúc 002. | Hợp đồng chung khai báo lệnh, vai trò, đầu ra và gate. Ánh xạ skill, tiêu đề tài liệu và kiểm tra riêng nằm trong adapter Spec Kit. |
| III. Tiếp tục từ trạng thái đã lưu | Đạt. Cần checkpoint trước tác động ngoài runner và sau quyết định. | SQLite ghi checkpoint, sự kiện và mức dùng trong cùng giao dịch. Nhật ký, snapshot và biên nhận có thể truy theo lượt, bước, lần thử và mã thao tác. |
| IV. Kiểm soát thực thi tự động | Đạt. Thiết kế đặt giới hạn và tách quyền gate, agent, worker. | Theo dõi cả ba giới hạn, xác minh năng lực chi phí khi mở phiên và bảo vệ gate cùng kết luận bên ngoài worktree. Kiểm thử hệ điều hành xác nhận agent được sửa tệp trong phạm vi nhưng thao tác xóa chưa được duyệt bị chặn ngay. |
| V. Tài liệu tiếng Việt | Đạt. | Kế hoạch, nghiên cứu, mô hình, hợp đồng và hướng dẫn nghiệm thu dùng tiếng Việt. |
| Vận hành và quy trình | Đạt. Lượt chạy tuần tự, có hai điểm duyệt và bàn giao khi không thể tiến hành an toàn. | Chỉ chuyển bước khi đã lưu gate đạt và quyết định duyệt hợp lệ nếu bước có điểm duyệt. Khi người phụ trách nộp bản sửa đổi hợp lệ, runner thu hồi điểm duyệt cũ và xử lý kết quả gate ngay tại bước duyệt. Merge, deploy và xóa cần quyết định riêng. |

Thiết kế chuyển sang lập danh sách công việc theo [hiến chương](../../.specify/memory/constitution.md). Việc bật hồ sơ thực tế cần quyết định thử nghiệm của người phụ trách và bằng chứng năng lực theo điều kiện 002. [Điều kiện thử nghiệm](../002-wsx-architecture-baseline/architecture.md#điều-kiện-xem-xét-thử-nghiệm)

## Thiết kế và thứ tự triển khai

1. Xây CLI, kiểm tra phạm vi tác vụ và hồ sơ tin cậy, từ chối `depends_on`, lưu trạng thái giao dịch và khóa điều phối. Chuẩn bị bộ giám sát thử nghiệm có biên nhận bền vững, khóa duyệt mẫu và cơ chế kiểm thử gián đoạn. [CLI](contracts/cli.md) · [Mô hình dữ liệu](data-model.md)
2. Đọc workflow SDD qua adapter và lưu bản khai báo theo lượt. Kết nối snapshot, gate của bốn bước và hai điểm duyệt ký theo phiên bản. Cấp đúng bản đã duyệt tại các đường dẫn Spec Kit đọc. Khi nhận bản sửa đổi hợp lệ, thu hồi điểm duyệt cũ và ghi ý định chạy lại gate trong cùng giao dịch. Gate đạt tạo điểm duyệt mới, gate trượt cho phép nộp bản khác, gate chưa xác minh dẫn đến bàn giao. [Adapter và gate](contracts/runner-adapter.md)
3. Áp dụng giới hạn tại các điểm chờ. Sau khi xác nhận phiên treo dừng an toàn, chạy gate và phân biệt đầu ra bắt buộc được xác minh là thiếu với tình trạng đầu ra chưa rõ. Áp dụng so sánh lỗi gốc và điều kiện thử lại cho kết luận trượt. Bàn giao khi kết luận chưa xác minh. [Quyết định về giới hạn](research.md#thời-gian-chi-phí-và-giới-hạn-thử-lại)
4. Hoàn thiện đối chiếu sau gián đoạn và mở lại bàn giao thiếu bằng chứng. Kiểm tra lỗi trước và sau lời gọi mở phiên hoặc chạy gate, mức dùng trong gián đoạn, tính duy nhất của tiến trình điều phối và việc giữ nguyên mã lượt.
5. Tích hợp hồ sơ Codex qua bộ giám sát. Kiểm chứng quyền của agent và worker trên Linux, gồm ghi được trong vùng được giao và chặn xóa tệp ngay khi thao tác. Chạy các ca SC-001 đến SC-009. Với tác vụ thật, kiểm tra năng lực chi phí và phê duyệt thử nghiệm trước khi mở phiên. [Nghiệm thu](quickstart.md)

## Cấu trúc dự án

```text
specs/003-wsx-sequential-runner/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── cli.md
│   └── runner-adapter.md
└── tasks.md                        # đầu ra giai đoạn lập danh sách công việc
```

Cấu trúc mã dự kiến ở gốc repo. Workflow hiện có được giữ làm nguồn khai báo của adapter. Gate trong repo là nguồn phân phối. Khi chạy, hồ sơ tin cậy và gate được cài ở vị trí do runner kiểm soát bên ngoài worktree được giao.

```text
pyproject.toml
src/wsx/
├── cli.py
├── runner.py
├── state.py
├── supervisor.py
├── adapters/
│   └── speckit.py
└── gates/
tests/
├── fixtures/
├── integration/
└── unit/
```
