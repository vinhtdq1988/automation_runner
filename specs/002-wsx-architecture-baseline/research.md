# Nghiên cứu thiết kế tài liệu wsx

## Phạm vi bàn giao

- **Quyết định** — Soạn hai tài liệu Markdown bằng tiếng Việt trong thư mục tính năng. `architecture.md` trình bày kiến trúc và điều kiện xem xét thử nghiệm. `baseline.md` tổng hợp hai ca lịch sử và giới hạn bằng chứng. Nghiệm thu bằng cách lần theo tình huống và đối chiếu nguồn.
- **Lý do** — Hai tài liệu phục vụ hai công việc khác nhau của người đọc và có thể dẫn chiếu qua lại từ khoảng trống quan sát đến điều kiện thử nghiệm. Hiến chương quy định các ràng buộc bắt buộc. Ý tưởng gốc cung cấp bối cảnh cho kiến trúc đề xuất. [Đặc tả](spec.md) · [Hiến chương](../../.specify/memory/constitution.md) · [Ý tưởng wsx](../../idea.txt)
- **Phương án đã xét** — Gộp tất cả vào một tài liệu hoặc triển khai runner. Việc chọn ngôn ngữ, driver phiên AI và định dạng trạng thái sẽ thuộc quyết định triển khai sau.

## Ranh giới tích hợp Spec Kit

- **Quyết định** — Mô tả một adapter Spec Kit cho luồng tuần tự. Adapter khai báo cách gọi bước, đầu ra và gate tương ứng. Runner điều phối theo khai báo và giữ việc chuyển bước, theo dõi giới hạn và lưu trạng thái. Mỗi phiên AI xử lý một bước cần suy luận. Người phụ trách quyết định tại các điểm cần duyệt.
- **Lý do** — Workflow SDD tại repo minh họa bước gọi lệnh và gate duyệt spec/plan. Đây là căn cứ để mô tả trách nhiệm của kit. Kết quả build/test của ca lịch sử có phạm vi riêng và được đối chiếu với bằng chứng của từng lượt. [Workflow SDD](../../.specify/workflows/speckit/workflow.yml) · [Bảng đối chiếu](../001-doi-chieu-spec-kit/report.md#bảng-đối-chiếu-hoạt-động)
- **Phương án đã xét** — Viết cứng các bước Spec Kit trong runner hoặc quy định ngay YAML và lệnh gọi. Hợp đồng logic đủ để mô tả cách thay kit. Tên lệnh, driver và định dạng trao đổi có thể chọn khi thử nghiệm được duyệt.

## Trạng thái và phục hồi

- **Quyết định** — Gắn trạng thái đã lưu, nhật ký và đầu ra với tác vụ, lượt, bước và lần thử. Lưu kết quả gate trước khi chuyển bước. Khi gián đoạn, đối chiếu định danh và phạm vi bằng chứng để dùng kết quả đã xác minh, chờ tiếp đúng job, chạy lại kiểm tra an toàn trong giới hạn hoặc bàn giao.
- **Lý do** — Ca Codex nối được tiến độ cùng spec. Ca Claude nối được cùng tác vụ và đợt qua artifact. Hai ca cho thấy việc tìm lại tiến độ và việc nối đúng lượt hoặc job cần các căn cứ riêng. [Kết quả đối chiếu](../001-doi-chieu-spec-kit/report.md#kết-luận-chung) · [Hiến chương](../../.specify/memory/constitution.md)
- **Phương án đã xét** — Luôn chạy lại bước sau gián đoạn, hoặc suy ra gate đạt từ checkbox hoặc báo cáo phiên. Cả hai phương án đều có thể dẫn đến quyết định sai khi lần chạy trước còn hoạt động, có tác dụng phụ hoặc chỉ xác nhận một phần phạm vi.

## Gate trượt và phiên có dấu hiệu treo

- **Quyết định** — Khi gate trượt, kiểm tra lỗi có lặp y hệt và tác vụ có chạm bất kỳ giới hạn nào trước khi lọc nhật ký để mở phiên sửa lỗi. Với phiên có dấu hiệu treo, lưu định danh job, mốc tiến độ cuối và tín hiệu trạng thái quan sát được. Chờ tiếp khi có căn cứ job còn tiến triển hoặc đang chờ hợp lệ. Chạy gate sau khi xác nhận phiên đã kết thúc hoặc đã dừng an toàn theo quyền hiện có. Chỉ thử lại cùng bước nếu gate trượt, lỗi chưa lặp y hệt, tác vụ còn trong mọi giới hạn và việc chạy lại an toàn. Bàn giao nếu chạm giới hạn, phát hiện lỗi lặp y hệt sau gate trượt hoặc thiếu căn cứ để chờ hay thử lại an toàn.
- **Lý do** — Hiến chương yêu cầu dừng khi lỗi lặp y hệt kể cả khi còn ngân sách thử lại. Ca Claude cho thấy đầu ra có thể trống trong khi job vẫn được báo đang chạy. Mốc không đổi là tín hiệu cần đối chiếu với trạng thái của đúng job. Ngưỡng theo dõi cụ thể thuộc thiết kế thử nghiệm sau. [Hiến chương](../../.specify/memory/constitution.md) · [Diễn biến ca Claude](../001-doi-chieu-spec-kit/report.md#claude-t245t246--tiếp-tục-giữa-hai-phiên)
- **Phương án đã xét** — Thử lại mọi lần gate trượt còn ngân sách, hoặc coi đầu ra trống là đủ để mở job mới. Cách thứ nhất bỏ qua điều kiện dừng khi lỗi lặp y hệt. Cách thứ hai có thể tạo lần chạy trùng.

## Căn cứ và cách đo baseline

- **Quyết định** — Dùng báo cáo đối chiếu làm nguồn tổng hợp. Dẫn mã C1/C2/A1/A2 và dòng tương ứng qua báo cáo. Ghi riêng số lượt theo công cụ và mục đích, cùng mốc và phạm vi của từng khoảng UTC. Giữ riêng kết quả công cụ, báo cáo phiên, checkbox và việc còn mở. Dùng “chưa đo được” cho phép đo thiếu mốc, mẫu số hoặc dữ liệu phân bổ. Dùng “chưa xác minh” cho trạng thái thiếu căn cứ kết luận.
- **Lý do** — `exec` có thể chứa nhiều `write_stdin`, còn `wait` có thể đợi chính yêu cầu đang đọc phiên shell. `Monitor` khởi tạo, lượt đọc output và lệnh chờ bị chặn cũng có ý nghĩa khác nhau. Khoảng theo đồng hồ có thể gồm thực thi, suy luận và gián đoạn. Số token điều phối và thời gian thao tác tay thiếu dữ liệu để tính riêng. [Số liệu Codex](../001-doi-chieu-spec-kit/report.md#số-liệu-điều-phối) · [Số liệu Claude](../001-doi-chieu-spec-kit/report.md#số-liệu-điều-phối-1)
- **Phương án đã xét** — Cộng các loại gọi thành một tổng, dùng khoảng UTC làm thời gian thao tác tay hoặc lấy tổng token phiên làm số token điều phối. Các phép tính này thiếu đơn vị hoặc căn cứ phân bổ phù hợp.

## Đối chiếu chờ theo sự kiện ở AĐ8

- **Quyết định** — Ghi riêng lần `Bash` ghép `sleep 45` với đọc đầu ra bị chặn ở A2:289–290 và sáu lượt đọc đầu ra của job `b74xve5jv`. Dẫn từ số liệu đến AĐ8. Ghi phản hồi gợi ý dùng `Monitor` với điều kiện quan sát được hoặc chạy nền để nhận thông báo hoàn tất. Muốn xác nhận cách chờ theo sự kiện đã thu đúng kết quả, cần bản ghi sự kiện gắn với `b74xve5jv` và dấu vết thu kết quả của job đó qua sự kiện.
- **Lý do** — A2:290 xác nhận lệnh bị chặn trước khi thực thi. A2:292 đọc lại đầu ra, rồi A2:311–312 thu `DONE` qua lượt đọc cuối. Những dòng này xác nhận cách thu kết quả đã quan sát được. [Số liệu Claude](../001-doi-chieu-spec-kit/report.md#số-liệu-điều-phối-1) · [AĐ8](../001-doi-chieu-spec-kit/report.md#bảng-đối-chiếu-hoạt-động)
- **Phương án đã xét** — Tính lệnh bị chặn vào số lượt đọc thành công hoặc dùng các lượt khởi tạo `Monitor` cho job A1 làm căn cứ cho job A2. Số lượt sẽ sai phạm vi và dấu vết theo dõi thuộc một job khác.

## Điều kiện xem xét thử nghiệm

- **Quyết định** — Tập trung vào một luồng Spec Kit tuần tự. Trước khi xem xét, xác định việc còn lặp sau khi đối chiếu các cơ chế hiện có, và xác định bằng chứng nối kết quả hoặc bàn giao với đúng lượt. Giữ quyền duyệt của người phụ trách và các giới hạn theo hiến chương. Dành chạy song song, nhiều kit, đồ thị phụ thuộc và dashboard cho giai đoạn sau.
- **Lý do** — CĐ1 và AĐ7 ghi nhận việc đọc trạng thái lặp. CĐ5 cần cấu hình workflow đã áp dụng và log bước shell gắn mã thoát, hash và kết quả benchmark đúng bản dựng. CĐ6 cần checkpoint và dấu vết resume của cùng lượt. AĐ2 và AĐ6 cần dấu vết kết thúc, thông báo hoặc nối lại đúng job nền. AĐ4 cho thấy checkbox có thể cùng tồn tại với phần nghiệm thu cần bàn giao. [Bảng đối chiếu](../001-doi-chieu-spec-kit/report.md#bảng-đối-chiếu-hoạt-động) · [Quyết định đánh giá](../../.specify/assessments/phan-tich-idea-trong-idea-txt/decision.md)
- **Phương án đã xét** — Xem đọc lặp là đủ căn cứ để thử ngay hoặc mở rộng sang nhiều kit. Quyết định đánh giá hiện tại là `needs-clarification`. Các bằng chứng trên là điều kiện cho quyết định sau và được ghi lại trong tài liệu.
