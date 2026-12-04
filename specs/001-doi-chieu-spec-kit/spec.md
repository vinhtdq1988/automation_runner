# Đặc tả tính năng — Đối chiếu luồng Spec Kit

**Nhánh tính năng** — Chưa thiết lập  
**Ngày tạo** — 2026-12-03  
**Trạng thái** — Bản nháp đã chốt phạm vi A  
**Đầu vào** — [idea.txt](../../idea.txt), [định nghĩa vấn đề](../../.specify/assessments/phan-tich-idea-trong-idea-txt/problem.md), [nghiên cứu](../../.specify/assessments/phan-tich-idea-trong-idea-txt/research.md), [phương án A](../../.specify/assessments/phan-tich-idea-trong-idea-txt/concept.md) và [quyết định đánh giá](../../.specify/assessments/phan-tich-idea-trong-idea-txt/decision.md).

## Kịch bản người dùng và nghiệm thu

### Kịch bản 1 — Xác định phần việc chờ kiểm tra còn lặp lại (P1)

Người phụ trách triển khai muốn biết Spec Kit có thể đảm nhiệm những thao tác chờ nào trong ca Codex spec 009 để xác định phần điều phối thực sự còn thiếu.

**Lý do ưu tiên** — Đây là ca có dấu vết rõ về việc agent đọc lại trạng thái khi chờ kiểm tra.  
**Nghiệm thu độc lập** — Dùng bằng chứng đã lưu của spec 009 và quy trình Spec Kit liên quan để kiểm tra bảng đối chiếu, độc lập với ca Claude.

1. **Cho trước** các lượt triển khai và kết quả kiểm tra đã ghi nhận của spec 009, **khi** người đánh giá tái dựng ca, **thì** báo cáo chỉ ra hoạt động chờ và thu kết quả, phần cần suy luận, cùng nguồn chứng minh kết quả kiểm tra hoặc lý do kết quả chưa xác minh được.
2. **Cho trước** các hoạt động chờ đã nhận diện, **khi** đối chiếu từng hoạt động với Spec Kit đang dùng, **thì** báo cáo chỉ rõ hoạt động đã được đáp ứng, hoạt động còn thiếu hoặc hoạt động chưa đủ bằng chứng để kết luận, kèm căn cứ cho từng nhận định.

### Kịch bản 2 — Xác định điều kiện để tiếp tục hoặc bàn giao (P1)

Người tiếp nhận công việc muốn biết phiên trước đã để lại thông tin gì và phiên sau cần thêm gì để tiếp tục T245–T246, giữ được kết quả kiểm tra và quyền phê duyệt.

**Lý do ưu tiên** — Hai phiên liên tiếp cung cấp bằng chứng thực tế về việc tiếp tục cùng nhóm tác vụ.  
**Nghiệm thu độc lập** — Dùng bằng chứng từ hai phiên Claude để kiểm tra việc nối tác vụ, kết quả và thông tin bàn giao, độc lập với ca Codex.

1. **Cho trước** hai phiên có liên quan đến T245–T246, **khi** đối chiếu trạng thái giữa hai phiên, **thì** báo cáo ghi việc còn mở, kiểm tra đang chạy, kết quả xác minh được và bằng chứng nối từng sự kiện về đúng tác vụ hoặc phase.
2. **Cho trước** trạng thái và kết quả đã ghi nhận, **khi** đối chiếu với khả năng tiếp tục của Spec Kit, **thì** báo cáo nêu thông tin được mang sang, phần còn thiếu, khả năng lặp thao tác nếu có căn cứ và điều kiện cần để tiếp tục hoặc bàn giao.

### Kịch bản 3 — Quyết định có nên thử wsx hay không (P2)

Người phụ trách dự án muốn có đủ căn cứ để quyết định có thử wsx trên một luồng Spec Kit tuần tự hay tiếp tục dùng cơ chế hiện có hoặc thu thập thêm bằng chứng.

**Lý do ưu tiên** — Quyết định phụ thuộc vào khoảng trống có thể kiểm chứng và tín hiệu đủ rõ để nghiệm thu.  
**Nghiệm thu độc lập** — Rà soát quyết định dựa trên bảng đối chiếu và kiểm tra các dẫn chứng mà quyết định sử dụng.

1. **Cho trước** ít nhất một khoảng trống có bằng chứng và có thể truy về kết quả kiểm tra hoặc trạng thái bàn giao, **khi** người phụ trách rà soát, **thì** báo cáo mô tả phần việc có thể thử trên một luồng, tín hiệu nghiệm thu và điểm cần người có thẩm quyền phê duyệt.
2. **Cho trước** các cơ chế hiện có đã đáp ứng những hoạt động quan sát được hoặc bằng chứng còn thiếu, **khi** người phụ trách rà soát, **thì** báo cáo nêu căn cứ để dùng cơ chế hiện có hoặc ghi rõ cần bổ sung bằng chứng nào trước khi quyết định thử wsx.

### Trường hợp biên

- Log thiếu, kết thúc giữa lượt hoặc thiếu kết quả kiểm tra. Ghi phần xác minh được, đánh dấu phần chưa đủ bằng chứng và nêu nguồn cần bổ sung.
- Nhiều lượt đề cập cùng spec hoặc phase. Chỉ nối các lượt khi có tín hiệu đối chiếu, chẳng hạn mã spec hoặc task khớp với tiến độ hay kết quả kiểm tra.
- Báo cáo cuối phiên và kết quả kiểm tra khác nhau. Ghi rõ hai tín hiệu và trạng thái xác minh. Một kiểm tra đạt chỉ xác nhận phạm vi của kiểm tra đó.
- Tài liệu mô tả một khả năng nhưng chưa xác định được khả năng đó có áp dụng cho luồng đang dùng. Ghi điều kiện còn thiếu để xác minh.
- Log có số lượt đọc trạng thái, dấu thời gian hoặc tổng token nhưng thiếu token theo bước và phút thao tác tay. Ghi riêng số liệu quan sát được và phần chưa đo được.

## Yêu cầu

### Yêu cầu chức năng

- **FR-001** — Báo cáo phải đối chiếu đúng hai ca. Ca Codex spec 009 tập trung vào việc chờ và thu kết quả kiểm tra. Ca Claude T245–T246 tập trung vào việc tiếp tục giữa hai phiên. Mỗi ca phải dẫn tới bằng chứng đã lưu hoặc chỉ ra phần bằng chứng còn thiếu.
- **FR-002** — Với mỗi hoạt động chờ hoặc tiếp tục đã nhận diện, báo cáo phải ghi việc đã xảy ra, khả năng tương ứng của Spec Kit và mức đáp ứng theo một trong ba trạng thái gồm đã đáp ứng, còn thiếu và chưa đủ bằng chứng. Mỗi nhận định phải dẫn nguồn hoặc chỉ ra điều kiện cần xác minh.
- **FR-003** — Với mỗi lần thử hoặc tiếp tục có bằng chứng, báo cáo phải ghi spec, phase hoặc task liên quan, trạng thái trước và sau, kết quả kiểm tra và căn cứ nối sự kiện. Phần thiếu căn cứ phải được ghi là chưa xác minh.
- **FR-004** — Báo cáo phải phân biệt thao tác chờ và thu kết quả với các việc cần suy luận như đọc lỗi, sửa mã hay đánh giá kết quả. Với mỗi ca, phải chỉ ra tín hiệu xác nhận đạt gate hoặc thông tin tối thiểu để bàn giao, gồm việc còn mở, kết quả kiểm tra đã biết và lý do dừng nếu xác định được.
- **FR-005** — Báo cáo phải ghi số lượt đọc trạng thái và thời gian theo đồng hồ khi có số liệu, cùng phạm vi mà số liệu bao phủ. Phần token dành cho điều phối và thời gian thao tác tay phải được ghi là chưa đo được ở những chỗ log thiếu dữ liệu tương ứng.
- **FR-006** — Báo cáo phải đưa ra một kết luận có căn cứ. Nếu xác minh được khoảng trống và có tín hiệu để kiểm tra hoặc bàn giao, báo cáo phải nêu bước có thể thử trong một luồng tuần tự cùng tiêu chí nghiệm thu. Nếu cơ chế hiện có đáp ứng được, báo cáo phải nêu cơ chế đó. Nếu bằng chứng chưa đủ, báo cáo phải nêu bằng chứng cần bổ sung.
- **FR-007** — Việc đối chiếu chỉ sử dụng bằng chứng đã lưu và cơ chế hiện có. Mọi đề xuất thử nghiệm phải giữ quyền phê duyệt merge, deploy và xóa ở người có thẩm quyền. [Hiến chương wsx](../../.specify/memory/constitution.md)

### Thực thể chính

- **Ca lịch sử** — Một nhóm sự kiện liên quan đến cùng spec, phase hoặc task, có thể trải qua nhiều lượt.
- **Sự kiện điều phối** — Một lần chờ, thu kết quả, dừng, tiếp tục hoặc bàn giao, kèm căn cứ liên kết với ca lịch sử.
- **Nhận định đối chiếu** — Mức đáp ứng của một cơ chế Spec Kit đối với hoạt động được quan sát và căn cứ cho nhận định.
- **Kết luận đánh giá** — Quyết định đề xuất về việc thử wsx, dùng cơ chế hiện có hoặc bổ sung bằng chứng, kèm lý do và nguồn.

## Tiêu chí thành công

### Kết quả đo được

- **SC-001** — Cả 2 ca có một bản tái dựng mà người rà soát có thể lần theo đến nguồn. Các mốc chưa xác minh đều được ghi rõ.
- **SC-002** — 100% hoạt động chờ hoặc tiếp tục được báo cáo có trạng thái đối chiếu và căn cứ hoặc điều kiện cần xác minh. Mỗi ca có kết quả kiểm tra hoặc tình trạng bàn giao được xác định rõ, kể cả khi kết quả chưa xác minh được.
- **SC-003** — Từ báo cáo, người phụ trách xác định được ba nội dung: phần công cụ hiện tại xử lý được, phần còn cần agent hoặc người phụ trách, và bằng chứng để quyết định có nên thử wsx.
- **SC-004** — Có một kết luận chung cho hai ca. Mọi đề xuất thử nghiệm đều chỉ rõ ít nhất một khoảng trống có bằng chứng, một tín hiệu nghiệm thu và điểm phê duyệt áp dụng. Các số liệu chưa đo được đều có chú thích về giới hạn bằng chứng.

## Giả định và phụ thuộc

- Phạm vi đã được xác nhận là phương án A. Đầu ra là báo cáo đối chiếu hai ca lịch sử phục vụ quyết định, trong phạm vi nghiên cứu một kit với thời lượng dự kiến vài ngày. [Phương án A](../../.specify/assessments/phan-tich-idea-trong-idea-txt/concept.md#options)
- Phạm vi nghiên cứu dùng các trích dẫn và nhật ký lịch sử được phép đọc, cùng tài liệu và quy trình Spec Kit tương ứng. Khi thiếu bản ghi hoặc thông tin về cấu hình áp dụng, mức kết luận phụ thuộc vào bằng chứng còn truy được.
- Ngoài phạm vi gồm xây wsx, chạy lại tác vụ để lấy đường cơ sở, đo thêm thời gian thao tác tay, tích hợp nhiều kit, chạy song song, quản lý phụ thuộc giữa tác vụ, dashboard, thông báo và thay đổi cách kit viết đặc tả, triển khai, review hoặc phân tích lỗi. [Phạm vi phương án A](../../.specify/assessments/phan-tich-idea-trong-idea-txt/concept.md#out-of-scope-for-the-recommended-option)
