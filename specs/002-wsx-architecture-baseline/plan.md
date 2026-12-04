# Kế hoạch triển khai tài liệu kiến trúc và baseline cho wsx

**Nhánh tính năng** — `002-wsx-architecture-baseline` là mã nhánh do Spec Kit trả về từ thư mục tính năng. Nhánh Git hiện tại là `master`.  
**Ngày** — 2026-12-04  
**Đầu vào** — [Đặc tả tính năng](spec.md)

## Tóm tắt

Bàn giao `architecture.md` để người phụ trách lần theo trách nhiệm, kiểm tra, phục hồi và bàn giao, kể cả khi phiên có dấu hiệu treo. Bàn giao `baseline.md` để tra hai ca Codex spec 009 và Claude T245–T246 theo nguồn, phạm vi và cách đo. Với ca Claude, dẫn từ lệnh chờ bị chặn đến AĐ8, cơ chế chờ theo sự kiện được gợi ý và bằng chứng còn thiếu để xác nhận kết quả của đúng job. Kiến trúc mô tả một adapter Spec Kit chạy tuần tự và dẫn từ các giới hạn bằng chứng đến điều kiện xem xét thử nghiệm. [Nghiên cứu thiết kế](research.md)

## Bối cảnh kỹ thuật

| Hạng mục | Lựa chọn |
| --- | --- |
| Ngôn ngữ và định dạng | Markdown tiếng Việt, giữ định danh và thuật ngữ chuyên ngành trong nguồn. |
| Nguồn và phụ thuộc | Đặc tả, hiến chương 1.0.0, ý tưởng wsx, báo cáo đối chiếu, hồ sơ đánh giá và YAML SDD của repo. |
| Lưu trữ | Tệp trong repo. Tệp trạng thái, nhật ký và đầu ra của runner được mô tả ở mức khái niệm. |
| Nghiệm thu | Đọc Markdown, chạy lệnh kiểm tra tài liệu và đối chiếu nguồn theo ba kịch bản. |
| Nền tảng | Trình đọc Markdown. Hướng dẫn dùng PowerShell tại repo. Nền tảng chạy runner thuộc quyết định triển khai sau. |
| Loại bàn giao | Tài liệu kiến trúc đề xuất và baseline lịch sử. |
| Mục tiêu | Truy được 5/5 tình huống, cả 2 ca và 100% số liệu kèm đơn vị, phạm vi và căn cứ. Dẫn chiếu cho phép truy khoảng trống và điều kiện thử nghiệm trong một lượt rà soát. |
| Giới hạn | Mọi kết luận theo phạm vi nguồn. Thiếu dữ liệu đo hoặc thiếu căn cứ kết luận phải ghi trạng thái và lý do. |
| Phạm vi thử nghiệm đề xuất | Một luồng Spec Kit tuần tự. Chạy song song, nhiều kit, phụ thuộc giữa tác vụ và dashboard thuộc lộ trình sau thử nghiệm. |

## Kiểm tra hiến chương

Cổng kiểm tra trước nghiên cứu đạt theo phạm vi tài liệu. Sau thiết kế, đối chiếu từng nguyên tắc và ràng buộc với các tài liệu Phase 1. [Hiến chương wsx](../../.specify/memory/constitution.md)

| Điều khoản | Đối chiếu sau thiết kế |
| --- | --- |
| I. Runner điều phối workflow | Đạt. Runner chọn, chờ, phát hiện treo, kiểm tra và quyết định thử lại hoặc dừng. Mỗi phiên AI xử lý một bước cần suy luận. [Hợp đồng adapter](contracts/runner-adapter.md) |
| II. Tích hợp kit qua adapter | Đạt. Adapter xác định cách gọi, đầu ra và gate. Việc thay kit dựa vào cùng hợp đồng logic. [Hợp đồng adapter](contracts/runner-adapter.md) |
| III. Tiếp tục từ trạng thái đã lưu | Đạt. Runner lưu checkpoint sau bước, liên kết trạng thái, nhật ký và đầu ra với đúng lượt, và đối chiếu trước khi tiếp tục. [Mô hình dữ liệu](data-model.md) |
| IV. Kiểm soát thực thi | Đạt. Số lần thử lại, thời gian và chi phí đều có giới hạn. Agent dùng quyền tối thiểu và quyền sửa gate được loại trừ. Gate nằm ngoài worktree. [Hợp đồng adapter](contracts/runner-adapter.md) |
| V. Tài liệu tiếng Việt | Đạt. Phần diễn giải của các tài liệu dùng tiếng Việt. |
| Ràng buộc vận hành | Đạt. Người phụ trách duyệt trước merge, deploy hoặc xóa. Khi mở rộng song song, mỗi tác vụ có worktree riêng và tuân thủ `max_sessions`. Tác vụ có `depends_on` chỉ bắt đầu khi mọi tác vụ tiền đề đã đạt gate và được merge vào nhánh cơ sở. [Hướng dẫn nghiệm thu](quickstart.md) |
| Quy trình và quản trị | Đạt. Runner chạy gate sau khi mỗi phiên kết thúc và chỉ chuyển bước khi gate đạt. Khi gate trượt, runner chỉ lọc nhật ký lỗi và mở phiên mới cho cùng bước nếu lỗi chưa lặp y hệt và tác vụ còn trong mọi giới hạn. Lỗi lặp y hệt hoặc chạm bất kỳ giới hạn nào dẫn đến dừng và bàn giao. Rà soát theo hiến chương trước merge. [Chuyển trạng thái](data-model.md#chuyển-trạng-thái-dự-kiến) |

## Cấu trúc dự án

```text
specs/002-wsx-architecture-baseline/
  spec.md
  plan.md
  research.md
  data-model.md
  contracts/runner-adapter.md
  quickstart.md
  tasks.md        # Giai đoạn lập danh sách công việc
  architecture.md # Tài liệu cần soạn theo FR-001 đến FR-003 và FR-006
  baseline.md     # Tài liệu cần soạn theo FR-004 đến FR-006
```

Đặt bộ tài liệu cạnh đặc tả để người đọc theo được các liên kết. `architecture.md` chứa phần điều kiện xem xét thử nghiệm và dẫn sang `baseline.md` để tra bằng chứng. Hợp đồng trong `contracts/` mô tả giao diện logic dự kiến. Tính năng hiện tại chỉ yêu cầu bàn giao tài liệu.

## Kết quả nghiên cứu và thiết kế

- **Phase 0** — Chọn cách tổ chức tài liệu, ranh giới runner–adapter, quy tắc phục hồi, nguồn baseline và điều kiện xem xét thử nghiệm. Các thiếu hụt bằng chứng lịch sử được ghi làm nội dung baseline và điều kiện cho quyết định sau. [Nghiên cứu](research.md)
- **Phase 1** — Xác định thực thể, chuyển trạng thái và cách truy nguồn của hai ca. Định nghĩa thông tin trao đổi giữa runner và adapter. Viết kịch bản nghiệm thu cho ba tiêu chí thành công. [Mô hình dữ liệu](data-model.md) · [Hợp đồng adapter](contracts/runner-adapter.md) · [Hướng dẫn nghiệm thu](quickstart.md)

| Phạm vi nghiệm thu | Nơi bàn giao | Cách kiểm tra |
| --- | --- | --- |
| FR-001 | `architecture.md` | Đối chiếu trách nhiệm của runner, kit, AI, người phụ trách và cách thay kit qua adapter. |
| FR-002 và SC-001 | `architecture.md` | Lần theo 5/5 tình huống, gồm hai ca gate trượt còn trong mọi giới hạn với quyết định khác nhau tùy lỗi có lặp y hệt hay chưa. Kiểm tra thêm dấu hiệu phiên treo, thông tin cần lưu và căn cứ để chờ, thử lại hoặc bàn giao khi tác vụ vẫn còn trong mọi giới hạn. |
| FR-003 | `architecture.md` | Đối chiếu giới hạn, quyền, bảo vệ gate, phê duyệt và điều kiện chạy song song với hiến chương. |
| FR-004 và SC-002 | `baseline.md` | Đối chiếu hai ca, nguồn, cách đếm, mốc UTC và trạng thái kiểm tra. |
| FR-005 | `baseline.md` | Đối chiếu mức đáp ứng của Spec Kit, giới hạn số liệu và bằng chứng cần bổ sung. Từ số liệu của lệnh chờ rồi đọc đầu ra bị chặn ở A2:289–290, truy đến AĐ8, các cơ chế chờ theo sự kiện được gợi ý và dấu vết cần có để xác nhận đã thu kết quả của đúng job. [Bảng đối chiếu](../001-doi-chieu-spec-kit/report.md#bảng-đối-chiếu-hoạt-động) |
| FR-006 và SC-003 | Mục xem xét thử nghiệm trong `architecture.md` và các dẫn chiếu tới `baseline.md` | Truy hoạt động lặp, giới hạn bằng chứng và điều kiện đánh giá một luồng tuần tự. |

## Theo dõi độ phức tạp

Các mục kiểm tra hiến chương đều đạt ở mức thiết kế tài liệu.
