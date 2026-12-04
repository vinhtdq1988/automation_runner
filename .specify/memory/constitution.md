<!--
Báo cáo tác động đồng bộ
- Phiên bản mẫu chưa phát hành → 1.0.0.
- Thiết lập năm nguyên tắc I–V theo spec.txt và yêu cầu về ngôn ngữ tài liệu.
- Hoàn thiện các mục Ràng buộc vận hành, Quy trình thực hiện và Quản trị.
- Mục bị loại bỏ — không có.
- Việc cần theo dõi — không có.
-->

# Hiến chương dự án wsx

## Nguyên tắc cốt lõi

### I. Runner điều phối workflow

Runner phải dùng script để chọn bước tiếp theo, chờ kết quả, kiểm tra gate, phát hiện
phiên bị treo và quyết định khi nào thử lại hoặc dừng. Mỗi phiên AI chỉ xử lý một bước
cần suy luận, như viết đặc tả, viết mã, rà soát hoặc phân tích lỗi.

### II. Tích hợp kit qua adapter

Mỗi adapter phải khai báo cách gọi kit, đầu ra mong đợi và gate dùng để xác nhận
hoàn thành. Việc thay kit phải thực hiện qua adapter mà không sửa logic điều phối
của runner.

### III. Tiếp tục từ trạng thái đã lưu

Runner phải lưu trạng thái sau mỗi bước để có thể tiếp tục sau khi bị gián đoạn.
Các phiên phải trao đổi qua tệp trạng thái, nhật ký và tệp kết quả.

### IV. Kiểm soát việc thực thi tự động

Mỗi tác vụ tự động phải có giới hạn số lần thử lại, thời gian và chi phí, đồng thời
chạy với quyền tối thiểu. Gate phải nằm ngoài worktree của tác vụ và quyền của
agent phải loại trừ thao tác sửa gate.

### V. Tài liệu dự án bằng tiếng Việt

Phần diễn giải trong tài liệu dự án phải viết bằng tiếng Việt, trừ các thuật ngữ
chuyên ngành. Mỗi nguyên tắc trong hiến chương phải được trình bày trong một hoặc
hai câu.

## Ràng buộc vận hành

- Khi chạy song song, mỗi tác vụ phải có worktree riêng và tổng số phiên đồng thời
  phải tuân thủ `max_sessions`.
- Runner chỉ được mở phiên cho tác vụ có `depends_on` sau khi mọi tác vụ phụ thuộc
  đã đạt gate và được merge vào nhánh cơ sở.
- Người phụ trách phải phê duyệt trước khi merge, deploy hoặc thực hiện thao tác xóa.

## Quy trình thực hiện

1. Sau khi mỗi phiên kết thúc, runner phải chạy gate của bước và chỉ chuyển sang bước
   tiếp theo khi gate đạt.
2. Khi gate thất bại, runner phải lọc nhật ký lỗi và mở phiên mới để xử lý lỗi nếu
   tác vụ còn trong giới hạn. Khi lỗi lặp lại y hệt hoặc chạm một giới hạn, runner
   phải dừng tác vụ và chuyển cho người phụ trách.

## Quản trị

- Hiến chương được ưu tiên khi có mâu thuẫn với quy trình hoặc hướng dẫn nội bộ của
  dự án.
- Đề xuất sửa đổi phải ghi rõ nội dung, lý do, tác động và kế hoạch chuyển đổi nếu
  cần. Người phụ trách dự án phải phê duyệt trước khi áp dụng.
- Tăng phiên bản MAJOR khi bỏ hoặc định nghĩa lại quy tắc theo cách không tương thích,
  MINOR khi bổ sung nguyên tắc hoặc mở rộng yêu cầu, và PATCH khi sửa câu chữ mà
  không đổi nghĩa.
- Mỗi pull request phải được rà soát theo các điều khoản áp dụng. Mọi điểm chưa
  tuân thủ phải được xử lý trước khi merge.

**Phiên bản** 1.0.0 | **Ngày thông qua** 2026-12-03 | **Sửa đổi lần cuối** 2026-12-03
