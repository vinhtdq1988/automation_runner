# Đặc tả tính năng — Tài liệu kiến trúc và baseline cho wsx

**Nhánh tính năng** — Chưa thiết lập  
**Ngày tạo** — 2026-12-04  
**Trạng thái** — Bản nháp  
**Đầu vào** — “Triển khai tài liệu kiến trúc và base-line cho wsx”

## Kịch bản người dùng và nghiệm thu

### Kịch bản 1 — Rà soát kiến trúc dự kiến (P1)

Người phụ trách dự án muốn hiểu wsx điều phối công việc như thế nào, kit và AI chịu trách nhiệm phần nào, và ở đâu cần người phê duyệt. Kiến trúc mô tả hướng đi của wsx ở giai đoạn đề xuất.

**Lý do ưu tiên** — Phân vai và điều kiện chuyển bước là căn cứ để đánh giá các phương án tiếp theo theo hiến chương.  
**Nghiệm thu độc lập** — Đối chiếu tài liệu kiến trúc với hiến chương rồi lần theo các luồng đạt kiểm tra, lỗi và gián đoạn.

1. **Cho trước** một bước cần AI xử lý, **khi** người rà soát lần theo lượt chạy, **thì** xác định được phần điều phối do script của runner thực hiện, phần việc AI xử lý trong phiên, kết quả cần thu và gate xác nhận bước đã đạt.
2. **Cho trước** các tình huống gate trượt, lỗi lặp y hệt, chạm giới hạn hoặc gián đoạn, **khi** người rà soát đọc luồng tương ứng, **thì** xác định được điều kiện thử lại, tiếp tục hoặc dừng, thông tin cần bàn giao, cách bảo vệ gate và các điểm cần người phụ trách duyệt. Nếu gate trượt vì lỗi lặp y hệt dù tác vụ vẫn còn trong mọi giới hạn, runner dừng và bàn giao cho người phụ trách.
3. **Cho trước** dấu hiệu phiên bị treo khi tác vụ vẫn còn trong mọi giới hạn, **khi** người rà soát đọc luồng theo dõi, **thì** xác định được dấu hiệu runner ghi lại và căn cứ để tiếp tục chờ, thử lại hoặc bàn giao.

### Kịch bản 2 — Đối chiếu baseline từ các ca đã ghi nhận (P2)

Người đánh giá muốn tra baseline, tức đường cơ sở của quy trình hiện tại, để so sánh với một phương án wsx trong tương lai.

**Lý do ưu tiên** — Mỗi nhận định về lợi ích cần có số liệu và phạm vi quan sát tương ứng.  
**Nghiệm thu độc lập** — Đọc baseline cùng báo cáo đối chiếu hiện có, rồi kiểm tra nguồn, phạm vi và cách đếm của các số liệu được trình bày.

1. **Cho trước** ca Codex spec 009 và ca Claude T245–T246, **khi** người đánh giá tra từng ca, **thì** tìm được hoạt động điều phối, kết quả hoặc trạng thái bàn giao, số lượt theo dõi và thời gian quan sát có căn cứ, kèm cách đo và nguồn.
2. **Cho trước** một nhận định về token, thời gian thao tác tay, khả năng nối lại đúng lượt chạy hoặc khả năng tự chờ trong cấu hình hiện tại, **khi** người đánh giá kiểm tra bằng chứng, **thì** thấy mức xác minh và dữ liệu còn thiếu cho từng nhận định.
3. **Cho trước** lệnh chờ rồi đọc đầu ra bị chặn trong ca Claude, **khi** người đánh giá lần từ số liệu đến phần đối chiếu cơ chế, **thì** xác định được lệnh nào bị chặn, cơ chế chờ theo sự kiện nào được gợi ý và bằng chứng nào còn thiếu để xác nhận cơ chế đó đã thu kết quả của đúng job.

### Kịch bản 3 — Xác định điều kiện xem xét thử nghiệm (P3)

Người lập kế hoạch muốn biết một thử nghiệm tuần tự với Spec Kit sẽ kiểm tra điều gì và cần bằng chứng nào trước khi xin quyết định triển khai.

**Lý do ưu tiên** — Phạm vi và tiêu chí rõ giúp người phụ trách quyết định có nên đầu tư vào runner.  
**Nghiệm thu độc lập** — Dùng mục phạm vi và các dẫn chiếu trong bộ tài liệu để truy từ ca quan sát đến điều kiện xem xét thử nghiệm.

1. **Cho trước** kết luận đánh giá đang cần làm rõ, **khi** người phụ trách rà soát hướng thử nghiệm, **thì** thấy phạm vi một kit chạy tuần tự, các hạng mục dành cho giai đoạn sau, bằng chứng còn thiếu và điều kiện cần đáp ứng trước khi ra quyết định.

### Trường hợp biên

- Nếu số liệu thiếu mốc đầu, mốc cuối hoặc mẫu số, ghi phần còn thiếu và gắn nhãn “chưa đo được” cho phép đo liên quan.
- Nếu báo cáo phiên, checkbox và kết quả kiểm tra có phạm vi hoặc mức xác minh khác nhau, ghi riêng từng tín hiệu cùng nguồn và giữ trạng thái “chưa xác minh” cho phần chưa đối chiếu được.
- Nếu gián đoạn để lại một kiểm tra chưa rõ kết quả, luồng dự kiến mô tả căn cứ cần có để tiếp tục, điều kiện chạy lại và thông tin cần bàn giao khi thiếu căn cứ.

## Yêu cầu

### Yêu cầu chức năng

- **FR-001** — Tài liệu kiến trúc phải nêu mục đích và ranh giới của wsx, trách nhiệm của runner, kit, AI và người phụ trách. Tài liệu phải mô tả cách runner dùng script để chọn bước, chờ kết quả, chạy gate, phát hiện phiên treo và quyết định thử lại hoặc dừng. Mỗi phiên AI xử lý một bước cần suy luận. Adapter quy định cách gọi kit, đầu ra mong đợi và gate, tức kiểm tra xác nhận bước đã hoàn thành. Việc thay kit được mô tả qua hợp đồng adapter và giữ nguyên logic điều phối của runner.
- **FR-002** — Tài liệu kiến trúc phải mô tả luồng từ nhận tác vụ đến hoàn tất hoặc bàn giao, cách lưu trạng thái sau từng bước và cách dùng trạng thái đã lưu khi tiếp tục. Runner chạy gate sau khi mỗi phiên kết thúc và chỉ chuyển bước khi gate đạt. Khi gate trượt, runner dừng và bàn giao cho người phụ trách nếu lỗi lặp y hệt hoặc tác vụ chạm bất kỳ giới hạn nào. Runner chỉ lọc nhật ký lỗi và mở phiên mới cho cùng bước khi lỗi chưa lặp y hệt và tác vụ vẫn còn trong mọi giới hạn. Với phiên có dấu hiệu treo, luồng phải nêu dấu hiệu cần ghi và căn cứ để tiếp tục chờ, thử lại hoặc bàn giao trong phạm vi các giới hạn.
- **FR-003** — Tài liệu kiến trúc phải truy được về các ràng buộc trong hiến chương, gồm giới hạn lần thử, thời gian và chi phí, quyền tối thiểu, gate được bảo vệ khỏi sửa đổi bởi agent và người có thẩm quyền duyệt trước merge, deploy hoặc xóa. Với hướng mở rộng chạy song song, phải nêu điều kiện cô lập công việc, giới hạn đồng thời và chỉ bắt đầu tác vụ phụ thuộc sau khi tác vụ trước đã đạt gate và được merge.
- **FR-004** — Baseline phải bao quát hai ca Codex spec 009 và Claude T245–T246. Mỗi ca phải ghi phạm vi quan sát, việc điều phối, kết quả kiểm tra hoặc trạng thái bàn giao, số lượt đọc hoặc chờ, và khoảng thời gian có thể xác định. Mỗi phép đo phải có đơn vị, cách đếm hoặc mốc đo và nguồn đủ để người đọc tra lại.
- **FR-005** — Baseline phải ghi hoạt động Spec Kit đã đáp ứng, phần còn thiếu trong lượt quan sát, và phần chưa đủ bằng chứng. Phải ghi giới hạn khi dùng thời gian theo đồng hồ, trạng thái phép đo token điều phối và thời gian thao tác tay, cùng bằng chứng còn thiếu để xác minh việc tự chờ và tiếp tục đúng lượt chạy. Với lệnh chờ rồi đọc đầu ra bị chặn trong ca Claude, baseline phải dẫn từ số liệu đến sự kiện AĐ8 trong báo cáo đối chiếu, ghi cơ chế chờ theo sự kiện được gợi ý và bằng chứng còn thiếu để xác nhận cơ chế đó đã thu kết quả của đúng job.
- **FR-006** — Bộ tài liệu phải nêu thử nghiệm đề xuất với một kit chạy tuần tự và bằng chứng cần bổ sung để xem xét thử nghiệm. Điều kiện xem xét gồm xác nhận phần việc còn thiếu sau khi đối chiếu cơ chế hiện có, truy được kết quả hoặc điểm bàn giao về đúng lượt, và giữ quyền phê duyệt theo hiến chương. Các mục chạy song song, nhiều kit, phụ thuộc giữa các tác vụ và dashboard thuộc lộ trình sau thử nghiệm.

### Thực thể chính

- **Tác vụ và bước** — Đơn vị công việc và giai đoạn thực hiện, có đầu ra mong đợi, kết quả kiểm tra và điều kiện chuyển bước.
- **Lượt chạy và bàn giao** — Tiến độ đã ghi nhận của một tác vụ, gồm bước hiện tại, kết quả đã xác minh, việc còn mở và người tiếp nhận khi cần.
- **Quan sát baseline** — Một sự kiện hoặc phép đo thuộc một ca lịch sử, có phạm vi, nguồn và mức xác minh.

## Tiêu chí thành công

### Kết quả đo được

- **SC-001** — Người rà soát lần theo được 5/5 tình huống trong tài liệu kiến trúc gồm gate đạt, gate trượt vì lỗi chưa lặp y hệt khi tác vụ còn trong mọi giới hạn, lỗi lặp y hệt khi tác vụ còn trong mọi giới hạn, chạm giới hạn và gián đoạn. Với mỗi tình huống, họ xác định được quyết định kế tiếp và vai trò chịu trách nhiệm từ tài liệu. Trong tình huống lỗi lặp y hệt, quyết định phải là dừng và bàn giao cho người phụ trách.
- **SC-002** — Cả 2 ca baseline có nguồn tra lại được. 100% số lượt và khoảng thời gian được báo cáo có đơn vị, phạm vi và căn cứ đo. Mỗi chỉ số thiếu dữ liệu có ghi trạng thái và lý do.
- **SC-003** — Trong một lượt nghiệm thu tài liệu, người phụ trách xác định được từ các dẫn chiếu tối thiểu một hoạt động còn lặp, một giới hạn của bằng chứng và các điều kiện cần xác minh trước khi xem xét thử nghiệm.

## Giả định

- Phạm vi của tính năng là bàn giao tài liệu kiến trúc và baseline bằng tiếng Việt. Việc viết runner, chạy thử và đo lợi ích thực tế thuộc phạm vi của quyết định triển khai sau.
- Kiến trúc mô tả định hướng đề xuất. Hiến chương là căn cứ cho các ràng buộc bắt buộc, còn ý tưởng gốc cung cấp bối cảnh và lộ trình dự kiến. [Hiến chương wsx](../../.specify/memory/constitution.md) · [Ý tưởng wsx](../../idea.txt)
- Baseline lấy từ hai ca lịch sử trong báo cáo đối chiếu hiện có. Các kết luận giữ trong phạm vi hai ca và phụ thuộc vào nguồn đã lưu. Quyết định thử nghiệm đang chờ bổ sung bằng chứng. [Báo cáo đối chiếu Spec Kit](../001-doi-chieu-spec-kit/report.md) · [Quyết định đánh giá](../../.specify/assessments/phan-tich-idea-trong-idea-txt/decision.md)
