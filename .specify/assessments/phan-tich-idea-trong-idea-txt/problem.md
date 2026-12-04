# Problem Definition — Chi phí điều phối công việc phát triển phần mềm có AI

- **Slug** `phan-tich-idea-trong-idea-txt`
- **Created** 2026-12-03
- **Inputs used** [intake.md](intake.md) và [research.md](research.md)

## Problem Statement

Các lượt triển khai Spec Kit trên máy này có trường hợp agent phải kiểm tra trạng thái tiến trình nhiều lần, sửa rồi kiểm tra lại, hoặc dừng ở giữa do giới hạn sử dụng. Hai phiên Claude liên tiếp cũng xử lý cùng các task còn mở. Chi phí cần giảm là phần điều phối lặp lại và công khôi phục, đồng thời bảo toàn việc kiểm tra kết quả và quyền phê duyệt của người phụ trách. Log cho thấy hiện tượng này trong một kit, với cả Claude Code và Codex. Lượng token tiết kiệm được và thời gian thao tác của người dùng vẫn chưa được xác định. [Log triển khai](research.md#historical-implement-logs)

## Affected Users & Stakeholders

- Người dùng đã triển khai nhiều spec bằng Spec Kit qua Claude Code và Codex trên máy này. Tập mẫu có các lượt triển khai thực tế ở nhiều dự án. [Log triển khai](research.md#historical-implement-logs)
- Người có quyền phê duyệt merge, deploy hoặc xóa và người tiếp nhận việc khi lượt chạy vượt giới hạn. Vai trò cụ thể phụ thuộc vào luồng được chọn. [Yêu cầu ban đầu](intake.md)

## Goals

- Giảm phần công việc agent dành cho việc chờ, đọc trạng thái nhiều lần, thử lại và chuyển bước khi các quyết định có thể dựa vào trạng thái và tiêu chí kiểm tra đã xác định.
- Bảo toàn kết quả kiểm tra và quyền phê duyệt của con người đối với merge, deploy và xóa.
- Giữ đủ trạng thái để tiếp tục sau gián đoạn hoặc bàn giao khi hết giới hạn, với nguyên nhân dừng và việc còn mở có thể xác định được. [Ví dụ gián đoạn và tiếp tục](research.md#cases-from-the-logs)

## Non-Goals

- Thay đổi cách từng kit viết đặc tả, triển khai, review hoặc phân tích lỗi.
- Thay thế quyền quyết định của người phê duyệt đối với merge, deploy hoặc xóa.

## Success Metrics

Dùng log lịch sử làm đường cơ sở. Ở cấp tác vụ, đối chiếu các lượt theo spec hoặc phase, với cùng phạm vi và điều kiện hoàn thành. Mẫu lịch sử cung cấp số liệu ở cấp phiên hoặc lượt chính. Khi thiếu liên kết giữa các lượt hoặc thiếu tín hiệu kết quả, ghi rõ phạm vi quan sát. [Phương pháp và giới hạn](research.md#historical-implement-logs)

| Chỉ số | Đường cơ sở từ log |
| --- | --- |
| Token | Có số liệu token trong 92 phiên Claude và 18 lượt Codex chính. Báo riêng input, cache và output theo định nghĩa từng công cụ. Chưa quy phần token về các bước điều phối hay tổng hợp đầy đủ các lượt thử ở cấp tác vụ. |
| Thời gian | Trung vị thời gian theo đồng hồ khoảng 25 phút ở cả hai mẫu. Chưa có thời gian đến khi đạt điều kiện cho mọi tác vụ. |
| Điều phối và bàn giao | Codex có polling qua `write_stdin` trong 16/18 lượt. Claude có tin nhắn text tiếp theo trong 14/92 phiên và có ca tiếp tục cùng task qua hai phiên. Log không đo phút thao tác tay. |
| Hoàn thành và gián đoạn | Có kết quả kiểm tra hoặc báo cáo tiến độ cho từng ca được đối chiếu. Mỗi công cụ có hai ca dừng ở giới hạn sử dụng trong mẫu. Tỷ lệ hoàn thành cần mẫu số theo phạm vi task và kết quả kiểm tra có thể xác nhận. |

## Cost of Inaction

Các lượt kiểm tra dài tiếp tục tạo công việc theo dõi tiến trình trong agent. Khi chạm giới hạn, người tiếp tục cần xác định tiến trình đang ở đâu và task nào còn mở. Những việc này đã xuất hiện trong log. Lợi ích tăng thêm của một runner phụ thuộc vào phần còn lại sau khi tận dụng công cụ hiện có. [Các ca từ log](research.md#cases-from-the-logs) · [Phạm vi công cụ hiện có](research.md#evidence-against-the-idea)

## Open Questions

- Có thể nhận diện chính xác lượt thử, lần tiếp tục và kết quả kiểm tra theo cùng spec hoặc phase ở bao nhiêu ca?
- Bao nhiêu lần agent đọc trạng thái có thể bỏ qua mà vẫn giữ được kết quả, điểm bàn giao và quyền phê duyệt?
- Có ca lịch sử nào cần phối hợp nhiều kit trong cùng tác vụ, hoặc phải chờ tác vụ phụ thuộc được merge vào nhánh cơ sở?
- Phạm vi quyền chạy và quy tắc lưu log nào áp dụng nếu cần thay đổi cách theo dõi trạng thái?
