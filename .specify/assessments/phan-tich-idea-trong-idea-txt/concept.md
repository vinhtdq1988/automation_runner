# Concept — Giảm chi phí điều phối lượt phát triển phần mềm có AI

- **Slug** `phan-tich-idea-trong-idea-txt`
- **Created** 2026-12-03
- **Recommended option** A — Đối chiếu log với khả năng của Spec Kit

## Options

### Option A — Đối chiếu log với khả năng của Spec Kit

- **Sketch** Dùng kết quả phân tích các lượt triển khai đã có để chọn việc có thể giao lại cho công cụ. Bắt đầu với Spec Kit và hai ca quan sát được rõ nhất là chờ tiến trình kiểm tra và tiếp tục khi phiên dừng giữa chừng. Đối chiếu những việc này với khả năng của workflow hoặc công cụ đang dùng. Ví dụ, trên ca Codex spec 009, tách việc chờ tiến trình và thu kết quả khỏi việc đọc lỗi, sửa code và đánh giá tiêu chí. Ở ca Claude T245–T246, đối chiếu thông tin phiên trước đã để lại với thông tin phiên sau cần để tiếp tục. [Phân tích và các ca từ log](research.md#historical-implement-logs) · [Công cụ hiện có](research.md#prior-art)
- **Appetite** `small` (vài ngày là trần ngân sách cho việc đối chiếu một kit và các ca lịch sử đại diện). Phụ thuộc vào khả năng nối sự kiện công cụ với kết quả kiểm tra trong log đã lưu.
- **Trade-offs** Có thể quyết định dựa trên các lượt triển khai thật và tận dụng công cụ sẵn có. Log cung cấp số lượt gọi và thời gian theo đồng hồ. Lượng token có thể tránh được, thời gian thao tác tay và hiệu quả tương đối của wsx chưa thể xác định từ các số liệu này.
- **Rabbit holes** Định gán toàn bộ token cho polling, suy ra giờ thao tác từ timestamp, hoặc chuẩn hóa toàn bộ log của cả hai công cụ trước khi chốt ca áp dụng đầu tiên.

### Option B — Thử wsx trên một luồng tuần tự

- **Sketch** Trong một luồng dùng một kit, wsx xử lý việc chờ, nhận kết quả kiểm tra và quyết định tiếp tục hay bàn giao khi dừng giữa chừng. Kit vẫn đảm nhiệm phần triển khai và phân tích lỗi. Giới hạn thử lại và quyền phê duyệt của người phụ trách vẫn áp dụng. [Các ca từ log](research.md#cases-from-the-logs) · [Yêu cầu ban đầu](intake.md)
- **Appetite** `medium` (vài tuần là trần ngân sách đề xuất). Độ tin cậy thấp cho đến khi xác định phần việc công cụ hiện có xử lý chưa đủ và tiêu chí bàn giao trong luồng đầu tiên.
- **Trade-offs** Có thể tập trung vào phần chờ hoặc phục hồi còn thiếu. Việc tiếp tục có thể nạp lại ngữ cảnh, lặp thao tác đã thực hiện, hoặc cần bàn giao nếu công việc còn dang dở. Bằng chứng hiện có mô tả chi phí trong luồng một kit.
- **Rabbit holes** Mở rộng sang nhiều kit, chạy song song, quản lý phụ thuộc giữa các tác vụ, hoặc xử lý tất cả dạng gián đoạn trong phạm vi đầu tiên.

## Recommendation

Chọn **A — Đối chiếu log với khả năng của Spec Kit**. Phân tích hồi cứu đã thấy Codex có polling trong 16/18 lượt implement và mỗi công cụ có hai ca dừng ở giới hạn sử dụng. Chuỗi Claude T245–T246 cho thấy giá trị của việc giữ trạng thái đủ để tiếp tục. Ưu tiên giảm số lần agent phải đọc lại trạng thái rồi giữ nguyên kết quả kiểm tra, điểm dừng và quyền duyệt. Dùng các lượt đã lưu làm đường cơ sở. Chỉ cân nhắc phạm vi B khi chỉ ra được một bước lặp lại mà công cụ hiện có bỏ sót và xác định được kết quả, lỗi hoặc trạng thái bàn giao của bước đó trong log. [Số liệu và giới hạn từ log](research.md#historical-implement-logs)

## Out of Scope (for the recommended option)

- Chạy lại tác vụ để lấy đường cơ sở hoặc yêu cầu người dùng bấm giờ và ghi số lần can thiệp.
- Xây wsx, hỗ trợ nhiều kit, chạy song song, điều phối phụ thuộc giữa tác vụ, dashboard và thông báo.
- Thay đổi cách kit viết đặc tả, triển khai, review hoặc phân tích lỗi.
- Chuyển quyền duyệt merge, deploy hoặc xóa khỏi người có thẩm quyền.

## Assumptions to Validate

- Có thể nối sự kiện chờ, kết quả kiểm tra và task còn mở trong các ca đã chọn bằng log cục bộ. Giữ nguyên các điều kiện cho phép tiếp tục hoặc bàn giao.
- Khả năng của công cụ hiện có có thể đáp ứng một phần các ca quan sát được. Mức độ áp dụng phải được đối chiếu với hành vi trong log và điều kiện của luồng.
- Số lần gọi công cụ là chỉ số hoạt động điều phối. Muốn quy đổi thành lượng token có thể tránh được cần gắn mức dùng với từng bước. Thời gian thao tác tay thiếu trong log.
