# Đặc tả 004 – Extension cài đặt và vận hành wsx

**Nhánh làm việc** `master` tại thời điểm lập tài liệu  
**Ngày** 2026-12-05  
**Trạng thái** Bản nháp chờ duyệt

## Kịch bản người dùng và nghiệm thu

### P1 – Cài đặt và chạy mẫu

Người mới mở bảng wsx, kiểm tra điều kiện, chọn bản wsx đã cài hoặc thực hiện cài có hướng dẫn, rồi tạo và chạy tác vụ mẫu.

1. Khi đã có bộ cài tin cậy và các điều kiện nền tảng, người dùng hoàn thành cài đặt và thấy mã lượt mẫu từ bảng wsx.
2. Khi thiếu Python, Git, OpenSSH hoặc thiếu nguồn cài, bảng chỉ rõ điều kiện bị thiếu và cách xử lý. Sau khi khắc phục, người dùng có thể kiểm tra lại.

### P1 – Khởi chạy, theo dõi và tiếp tục đúng lượt

Người vận hành chọn tệp tác vụ cho môi trường đã cấu hình, khởi chạy và xem tiến độ, giới hạn và việc cần xử lý.

1. Khi một lượt đang chạy, bảng hiển thị mã lượt, bước, trạng thái và mức dùng đã xác minh. Sau khi mở lại trình soạn thảo, bảng tìm lại đúng lượt đã lưu hoặc cho phép nhập mã lượt đã biết.
2. Khi bộ điều phối bị gián đoạn, người dùng có thể yêu cầu tiếp tục cùng lượt. Nếu khóa còn thuộc tiến trình khác hoặc runner cần thêm bằng chứng, bảng hiển thị lý do và hành động tương ứng.
3. Khi thao tác thất bại hoặc lượt được bàn giao, người vận hành xem được trạng thái đã xác nhận, chẩn đoán và tham chiếu cần xử lý.

### P1 – Duyệt đặc tả và kế hoạch

Người phụ trách đọc đúng bản đầu ra của gate rồi quyết định duyệt hoặc từ chối. Công cụ hướng dẫn ký bằng công cụ của người phụ trách.

1. Khi runner chờ duyệt, người phụ trách có thể mở bản đã kiểm tra, xuất yêu cầu ký và chọn tệp chữ ký để nộp. Sau khi nộp, bảng hiển thị kết quả theo trạng thái của runner.
2. Khi đích duyệt thay đổi sau khi mở tài liệu hoặc chữ ký gắn với bản cũ, phiên bản mới vẫn chờ quyết định hợp lệ. Bảng yêu cầu tải lại bản hiện hành.

### Trường hợp biên

- Nhiều cửa sổ cùng theo dõi một lượt, nhấn khởi chạy hai lần, mất kết nối hoặc có phản hồi đến trễ.
- Tệp tác vụ hoặc hồ sơ sai, chữ ký thiếu hoặc hết hiệu lực, ngân sách chạm giới hạn, đường dẫn có khoảng trắng hoặc tiếng Việt.
- Một người mở repo chưa được tin cậy, chọn nhầm host chạy hoặc chuyển thư mục dự án giữa lúc đang xem.

## Yêu cầu

### Yêu cầu chức năng

- **FR-001** Giao diện hiển thị kết quả kiểm tra điều kiện, cho phép chọn bản wsx đã cài hoặc cài từ nguồn người dùng xác nhận và kiểm tra lại sau cài.
- **FR-002** Người dùng chạy được một lượt mẫu có hai điểm duyệt. Giao diện hiển thị rõ chế độ mẫu và môi trường dành cho tác vụ thật.
- **FR-003** Người vận hành chọn được tệp tác vụ đã chuẩn bị, xem tóm tắt trước khi khởi chạy và theo dõi lượt bằng mã trên đúng môi trường và thư mục trạng thái.
- **FR-004** Giao diện hiển thị bước hiện tại, mức dùng và giới hạn, trạng thái mới nhất, lỗi và bàn giao nếu có. Khi mất kết nối, giao diện đánh dấu thời điểm đọc thành công gần nhất.
- **FR-005** Người dùng có thể mở lượt cũ và yêu cầu tiếp tục một cách tường minh. Runner xác định khả năng tiếp tục và xử lý khóa.
- **FR-006** Người phụ trách mở được nội dung bất biến của đúng đích duyệt. Giao diện hỗ trợ xuất yêu cầu duyệt hoặc từ chối, ký bên ngoài và nộp chữ ký. Kết quả hiển thị phân biệt yêu cầu đã nhận với quyết định đã áp dụng.
- **FR-007** Mọi thao tác chạy và cài đặt cần dự án tin cậy và thao tác chủ động. Khóa riêng thuộc quyền kiểm soát của người phụ trách.
- **FR-008** Tiếp tục, retry, kiểm tra gate, xác minh chữ ký và áp dụng giới hạn dùng chính sách của runner. Tác vụ thật chỉ được mở khi đáp ứng quy trình thử nghiệm đã ký.
- **FR-009** Người dùng cài được gói extension thử nghiệm và có hướng dẫn bằng tiếng Việt để chạy mẫu, theo dõi và khôi phục lượt.

### Dữ liệu chính

- **Kết nối** gồm môi trường chạy, chương trình wsx và thư mục trạng thái.
- **Tham chiếu lượt** gồm kết nối, mã lượt và trạng thái cuối đã đọc.
- **Đích duyệt** gồm mã đích, phiên bản bất biến, tệp được kiểm tra và thao tác được phép.

## Tiêu chí thành công

- **SC-001** Ít nhất 4/5 người thử hoàn tất cài đặt wsx và ra đến lượt mẫu đầu tiên trong 10 phút sau khi đủ điều kiện và có sẵn gói cài.
- **SC-002** Luồng mẫu hoàn tất đủ sáu bước và hai quyết định ký. Mỗi tài liệu xem trước khớp bản được runner dùng cho bước kế tiếp.
- **SC-003** Với lượt quan sát được, giao diện hiển thị trạng thái mới trong vòng 5 giây trên máy nghiệm thu. Kịch bản mở lại và tiếp tục giữ mã lượt, lịch sử và mức dùng.
- **SC-004** Các ca chữ ký sai, đích cũ, repo chưa tin cậy và thao tác đồng thời đều cho kết quả được giải thích. Mỗi lần duyệt hợp lệ chỉ được áp dụng một lần cho đúng đích.
- **SC-005** Bản cài thử chạy được luồng mẫu trên Windows. Một lượt nhỏ trên hồ sơ Windows đã được phê duyệt xác nhận luồng thật trước khi nghiệm thu khả năng chạy thật.

## Giả định và phạm vi

- Bản đầu chọn VS Code Desktop, cài thử bằng gói nội bộ. Việc xây dựng, chạy mẫu và triển khai thật 004 dùng Windows cục bộ. Chạy thật phụ thuộc vào hồ sơ Windows mới đã qua nghiệm thu.
- Hồ sơ Windows cần môi trường cách ly đã xác minh, công cụ cưỡng chế ngân sách và quyết định thử nghiệm có chữ ký. Người vận hành nhập tệp tác vụ đã có theo hợp đồng 003.
- Phạm vi vận hành gồm cài, kiểm tra, khởi chạy, theo dõi, duyệt hoặc từ chối, tiếp tục và đọc bàn giao. Các thao tác nộp bản sửa đổi hoặc bằng chứng phục hồi dùng CLI theo hướng dẫn 003. Marketplace, cấu hình hồ sơ Linux tự động, lập lịch, dừng lượt, merge và deploy thuộc phạm vi sau 004.
