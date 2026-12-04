# Mô hình dữ liệu — Báo cáo đối chiếu Spec Kit

Các trường dưới đây nằm trong bảng và phần diễn giải của một báo cáo Markdown.

| Thực thể | Trường cần ghi |
| --- | --- |
| Ca lịch sử | Tên ca, spec/phase/task đã xác định, lượt hoặc phiên liên quan, dòng thời gian, kết quả kiểm tra hoặc tình trạng bàn giao, giới hạn nguồn. Báo cáo có đúng hai ca theo FR-001. |
| Sự kiện điều phối | Ca, mốc thời gian hoặc thứ tự trong log, lượt hoặc phiên, spec/phase/task liên quan, loại hoạt động, trạng thái trước và sau, phạm vi và kết quả kiểm tra nếu có, nguồn, căn cứ nối với các sự kiện hoặc trạng thái liên quan. |
| Nhận định đối chiếu | Hoạt động và sự kiện minh chứng, cơ chế Spec Kit và điều kiện áp dụng, trạng thái đáp ứng, nguồn hoặc điều kiện cần xác minh. Khi hữu ích, ghi ai thực hiện hoạt động và phần việc còn cần agent hoặc người phụ trách. |
| Kết luận đánh giá | Một quyết định chung cho cả hai ca, căn cứ từ bảng đối chiếu, cơ chế có thể dùng hoặc bằng chứng cần bổ sung. Nếu đề xuất thử wsx, ghi khoảng trống đã xác minh, một bước thử trong luồng tuần tự, tín hiệu nghiệm thu và điểm phê duyệt áp dụng. |

## Quan hệ và quy tắc kiểm tra

- Một ca có nhiều sự kiện. Ghi từng lần thử hoặc tiếp tục có bằng chứng. Mỗi hoạt động chờ hoặc tiếp tục đã nhận diện có một nhận định, có thể dẫn nhiều sự kiện cùng minh họa hoạt động đó.
- Loại hoạt động ghi rõ chờ, đọc trạng thái, thu kết quả, dừng, tiếp tục hoặc bàn giao. Ghi riêng phần cần suy luận như đọc lỗi, sửa mã hoặc đánh giá kết quả.
- Trạng thái sự kiện có thể đi từ đang chạy đến đạt, không đạt hoặc dừng. Một phiên sau có thể tiếp tục việc còn mở. Chỉ xác nhận chuyển trạng thái khi có bản ghi cùng spec, phase hoặc task và tín hiệu tiến độ hoặc kết quả phù hợp. Ghi “chưa xác minh” cho mốc còn thiếu căn cứ.
- Kết quả kiểm tra ghi phạm vi, trạng thái và bản ghi công cụ nếu có. Nếu kết quả công cụ và báo cáo cuối phiên khác nhau, ghi cả hai cùng phạm vi và mức xác minh.
- Trạng thái đối chiếu gồm **đã đáp ứng**, khi có căn cứ cơ chế áp dụng được và đáp ứng hoạt động, **còn thiếu**, khi có bằng chứng về phần hoạt động chưa được đáp ứng trong luồng liên quan, và **chưa đủ bằng chứng**, khi còn thiếu căn cứ về hoạt động, điều kiện áp dụng hoặc mức đáp ứng.
- Mục bàn giao của ca ghi việc còn mở, kiểm tra đang chạy nếu có, kết quả kiểm tra đã biết và lý do dừng nếu xác định được. Ca tiếp tục cũng ghi trạng thái đã mang sang, thông tin còn thiếu, điều kiện tiếp tục hoặc bàn giao và khả năng lặp thao tác nếu có căn cứ.
- Số liệu đi cùng ca hoặc lượt được đo, tên công cụ, loại lượt gọi, số lượt và mốc đầu cuối theo đồng hồ nếu có. Giữ số đếm theo từng công cụ khi lượt gọi có thể trùng. Ghi rõ phạm vi và các số liệu chưa đo được, đặc biệt là token điều phối và thời gian thao tác tay.
- Mỗi căn cứ chỉ rõ tệp hoặc tài liệu, số dòng, mã sự kiện hoặc mục đủ để tìm lại. Khi dùng phần trích đã lưu, dẫn vị trí phần trích và chỉ ra bản ghi trực tiếp nào còn thiếu để xác minh.
