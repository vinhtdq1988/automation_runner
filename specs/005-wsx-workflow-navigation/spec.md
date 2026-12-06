# Đặc tả 005 – Điều hướng và tiến trình workflow trong extension wsx

**Nhánh làm việc** `master` tại thời điểm lập tài liệu  
**Ngày** 2026-12-05  
**Trạng thái** Bản nháp chờ duyệt  
**Đầu vào** Làm rõ điều hướng, trạng thái từng bước, cấu trúc phân cấp và vòng lặp. Dùng tên và mã dễ hiểu thay cho UUID trên hành trình chính.

## Làm rõ

### Phiên 2026-12-05

- Q: Khi hai cửa sổ VS Code gửi yêu cầu chạy cùng một tác vụ trong cùng thư mục trạng thái, extension phải xử lý yêu cầu thứ hai thế nào? → A: Tạo hai lượt có mã riêng và cho phép chạy đồng thời, mỗi lượt trong một worktree riêng, trong giới hạn `max_sessions`.
- Q: Nếu một cửa sổ gửi yêu cầu khởi chạy khi runner đã dùng hết số phiên được phép chạy đồng thời, extension phải xử lý yêu cầu đó thế nào? → A: Tạo lượt ở trạng thái **Chờ khởi chạy**. Runner tự khởi chạy cùng lượt khi có chỗ và lượt đủ điều kiện.

## Kịch bản người dùng và nghiệm thu

### P1 – Biết cần làm gì khi mở bảng wsx

Người vận hành muốn thấy hành động phù hợp với tình trạng hiện tại của workspace và lượt đang xem.

**Kiểm tra độc lập** Mở bảng wsx lần lượt trong workspace chưa thiết lập, đã sẵn sàng, đã dùng hết số phiên được phép chạy đồng thời và đang có lượt cần xử lý.

1. Khi workspace chưa đủ điều kiện, bảng chỉ rõ điều kiện còn thiếu và dẫn đến thao tác thiết lập hoặc kiểm tra lại.
2. Khi kết nối sẵn sàng, người dùng có thể chạy theo chế độ đã chọn hoặc mở một lượt có sẵn. Khi runner tiếp nhận yêu cầu, bảng đưa người dùng tới tiến trình của lượt vừa tạo. Nếu đã dùng hết số phiên được phép chạy đồng thời, bảng hiển thị **Chờ khởi chạy** và lý do. Khi có chỗ và lượt đủ điều kiện, runner tự khởi chạy cùng lượt.
3. Khi lượt chờ duyệt, có thể tiếp tục hoặc cần bàn giao, bảng đưa người dùng đến việc cần xử lý và giải thích rõ nếu thao tác chưa khả dụng.

### P1 – Đọc tiến độ của cả lượt

Người vận hành muốn xác định nhanh đã xong phần nào, đang ở đâu và còn bước gì.

**Kiểm tra độc lập** Mở một lượt tại thời điểm đang chạy, đang kiểm tra gate và chờ duyệt kế hoạch. Gate là bước kiểm tra điều kiện do runner thực hiện.

1. Khi mở lượt, người dùng thấy đủ sáu bước theo thứ tự, bước hiện tại được đánh dấu, các bước có nhãn trạng thái bằng chữ.
2. Khi phiên AI kết thúc và gate đang kiểm tra, bước hiện tại hiển thị **Đang kiểm tra**. Khi gate đạt và người phụ trách chưa quyết định, bước duyệt hiển thị **Chờ duyệt**.
3. Khi đã nộp chữ ký và runner chưa áp dụng quyết định, bảng hiển thị **Chờ áp dụng quyết định** trên bước duyệt. Sau khi runner áp dụng quyết định, bảng hiển thị kết quả và vị trí mới của lượt nếu có.
4. Khi mất kết nối, bảng ghi thời điểm xác nhận gần nhất nếu có và cảnh báo dữ liệu cũ. Khi đổi lượt, phản hồi đến muộn của lượt trước không được cập nhật vào lượt mới.

### P1 – Theo dõi vòng thử lại và vòng sửa bản duyệt

Người vận hành và người phụ trách muốn biết mỗi vòng xảy ra ở bước nào, vì sao xảy ra và lần nào đang có hiệu lực.

**Kiểm tra độc lập** Mở một lượt có một lần thử lại bước AI và một lượt có bản sửa đổi được kiểm tra tại bước duyệt.

1. Khi runner mở lần thử thứ hai, người dùng thấy **Lần thử 1** và **Lần thử 2** dưới cùng bước AI, kèm kết quả từng lần và lý do thử lại đã được ghi nhận.
2. Khi người phụ trách mở bản duyệt, bảng chỉ rõ bản đang có hiệu lực. Nếu runner thu hồi bản cũ để kiểm tra bản sửa đổi, bản cũ vẫn xem được dưới dạng lịch sử trong phạm vi dữ liệu đã lưu và được đánh dấu hết hiệu lực.
3. Khi bản sửa đổi không đạt gate, bảng giữ vị trí ở bước duyệt và chỉ rõ việc cần làm. Khi runner xác nhận cần bàn giao, bảng hiển thị lý do và hành động được phép theo kết quả runner.

### P2 – Tìm và phân biệt lượt bằng tên dễ đọc

Người vận hành muốn mở lại hoặc trao đổi về một lượt mà không phải ghi nhớ UUID.

**Kiểm tra độc lập** Khởi chạy cùng một tác vụ từ hai cửa sổ VS Code khi còn đủ chỗ cho hai phiên. Sau đó mở lại hai lượt vừa tạo và một lượt cũ dùng UUID.

1. Hai lượt mới chạy đồng thời trong hai worktree riêng, có cùng tên tác vụ và mã dễ đọc riêng. Người dùng có thể sao chép mã của từng lượt để đối chiếu hoặc mở lại.
2. Khi mở lại bảng wsx, người dùng chọn được các lượt đã mở gần đây nhờ tên, ngữ cảnh và mã lượt.
3. Lượt cũ vẫn mở được bằng mã gốc. Nếu có tên tác vụ hoặc feature, bảng ưu tiên tên đó và để mã gốc trong thông tin chi tiết.

### Trường hợp biên

- Khi hai cửa sổ khởi chạy cùng tác vụ, phiên, đầu ra, kết quả gate và quyết định duyệt gắn với đúng mã và worktree của từng lượt. Khi tên tác vụ trùng hoặc cùng một mã tồn tại trong hai thư mục trạng thái, bảng phân biệt ngữ cảnh và gắn mọi thao tác với đúng lượt.
- Lượt đang chờ chỗ vẫn mở lại được bằng cùng mã sau khi mở lại VS Code. Sau khi runner tự khởi chạy, bảng hiển thị tiến trình của đúng lượt đó.
- Phiên đã kết thúc nhưng gate chưa xác minh, lượt bị từ chối, hoặc bàn giao khi vẫn còn bước chưa chạy. Tiến trình giữ trạng thái có căn cứ của từng bước.
- Đích duyệt đổi giữa lúc xem và nộp chữ ký. Bảng yêu cầu tải lại bản hiện hành và runner xác minh hiệu lực trước khi áp dụng.
- Lượt cũ thiếu tên hoặc lịch sử. Bảng dùng tên dự phòng, ghi rõ phần chưa xác định và cho phép sao chép tham chiếu gốc.

## Yêu cầu

### Yêu cầu chức năng

- **FR-001** Bảng wsx phải đưa ra hành động chính theo ngữ cảnh. Các ngữ cảnh tối thiểu gồm chưa cấp quyền, thiếu thiết lập, kết nối sẵn sàng, chờ khởi chạy, đang chạy hoặc kiểm tra, chờ duyệt, có thể tiếp tục, bàn giao và đã kết thúc. Khi thiếu điều kiện, bảng phải nêu lý do và đưa người dùng tới thao tác hoặc hướng dẫn tương ứng. Khi lượt đang chờ chỗ, bảng ưu tiên xem tiến trình và nêu lý do chờ. Khi đang chạy hoặc kiểm tra, bảng ưu tiên bước đang diễn ra. Khi đã kết thúc, bảng ưu tiên kết quả.
- **FR-002** Người dùng phải mở được lượt gần đây theo tên và ngữ cảnh gồm workspace, môi trường chạy và thư mục trạng thái. Bảng khôi phục lượt đã chọn khi mở lại workspace nếu kết nối tương ứng còn khả dụng. Người dùng cũng có thể mở bằng mã trong đúng thư mục trạng thái và quay lại danh sách lượt từ phần chi tiết.
- **FR-003** Bảng phải thể hiện phân cấp **Lượt chạy → Giai đoạn → Bước → Lịch sử của bước**. Với workflow Spec Kit hiện hành, ba giai đoạn lần lượt là **Đặc tả** gồm tạo và duyệt đặc tả, **Kế hoạch** gồm lập và duyệt kế hoạch, **Thực hiện** gồm tạo danh sách công việc và triển khai. Người dùng có thể mở chi tiết từng bước và nhận ra bước hiện tại trong toàn bộ tiến trình.
- **FR-004** Bảng phải dùng nhãn chữ để phân biệt **Chưa chạy**, **Chờ khởi chạy**, **Đang chạy**, **Đang kiểm tra**, **Chờ duyệt**, **Chờ áp dụng quyết định**, **Đã hoàn thành**, **Bị từ chối**, **Đã bàn giao** và **Chưa xác định**. Các nhãn xuất hiện theo tín hiệu quan sát được ở mức lượt hoặc bước phù hợp. Xem bản duyệt vẫn là **Chờ duyệt**. Chữ ký đã nhận chỉ chuyển thành quyết định đã áp dụng sau khi runner xác nhận. Bước AI chỉ hoàn thành khi có gate đạt đã lưu hoặc dấu vết chuyển bước xác nhận điều đó.
- **FR-005** Bảng phải chỉ rõ bước sinh đầu ra và bước duyệt đang chờ khi kiểm tra bản sửa đổi. Với lịch sử có căn cứ, bảng nhóm từng lần thử và kết quả kiểm tra dưới đúng bước AI, ghi thứ tự, lý do thử lại nếu có và lần hiện hành. Bản sửa đổi và quyết định duyệt nằm dưới đúng bước duyệt, có liên kết tới lần kiểm tra tương ứng và phân biệt bản hiện hành, bản đã duyệt và bản hết hiệu lực. Kiểm tra lại gate hoặc tiếp tục theo dõi cùng phiên giữ nguyên số lần thử. Chỉ phiên thử mới làm tăng số lần thử.
- **FR-006** Extension phải hiển thị tên lượt theo tên tác vụ hoặc feature, dùng tên tệp tác vụ hoặc tên dự phòng theo ngữ cảnh khi thiếu tên. Lượt mới được tạo qua extension, kể cả lượt chờ khởi chạy, phải có mã đọc được gồm phần tên ngắn và thành phần phân biệt, ví dụ `cap-nhat-bao-cao-02`. Mã phải ổn định sau khi tạo, sao chép được và duy nhất trong thư mục trạng thái, kể cả khi tạo đồng thời. Với tên thiếu hoặc khó chuẩn hóa, extension vẫn phải tạo được mã đọc được, chẳng hạn `luot-03`.
- **FR-007** Bảng phải ưu tiên tên lượt, tên bước, số lần thử và tên bản duyệt trong các mục điều hướng. Với lượt cũ, mã gốc vẫn dùng để mở, tiếp tục và truy vết, đồng thời sao chép được từ thông tin chi tiết. Khi hai mục trùng tên, bảng bổ sung mã dễ đọc, thời điểm hoặc ngữ cảnh đủ để phân biệt. Khi các dữ kiện đó thiếu hoặc trùng nhau, bảng cho phép đối chiếu tham chiếu gốc.
- **FR-008** Bảng phải đánh dấu dữ liệu cũ khi lần đọc thất bại, hiển thị thời điểm đọc thành công gần nhất nếu có và cho phép làm mới. Khi chưa có dữ liệu đủ để kết luận, bảng dùng **Chưa xác định**. Phản hồi cũ hơn trạng thái đã hiển thị hoặc thuộc lượt khác không được thay thế dữ liệu hiện hành. Thao tác cần đích duyệt hiện hành chỉ khả dụng sau khi xác minh được đích.
- **FR-009** Từ bước duyệt, người dùng phải truy cập được bản hiện hành, thao tác xuất yêu cầu ký, nộp chữ ký hoặc hướng dẫn CLI phù hợp với phiên bản wsx. Từ bước bàn giao, người dùng phải thấy lý do, bằng chứng hoặc quyết định còn thiếu, và cách tiếp tục khi đủ điều kiện. Hành động phải tuân theo quyền, giới hạn và quyết định của runner theo đặc tả 003 và 004.
- **FR-010** Khi hai cửa sổ VS Code khởi chạy cùng một tác vụ vào cùng thư mục trạng thái và còn đủ chỗ cho hai phiên, runner phải cho phép hai lượt có mã riêng chạy đồng thời. Mỗi lượt dùng một worktree riêng, tức thư mục làm việc Git riêng, và giữ trình tự sáu bước cùng các gate và điểm duyệt riêng. Runner phải bảo đảm tổng số phiên đang chạy không vượt quá `max_sessions`, kể cả khi nhận yêu cầu từ nhiều cửa sổ cùng lúc.
- **FR-011** Khi runner tiếp nhận yêu cầu khởi chạy hợp lệ và đã dùng hết số phiên theo `max_sessions`, runner phải lưu lượt với mã riêng, trạng thái chờ và lý do chờ. Bảng phải cho phép mở và theo dõi lượt bằng mã đó. Khi có chỗ và lượt vẫn đủ điều kiện, runner phải tự mở phiên đầu tiên cho cùng lượt, tuân theo quyền và giới hạn áp dụng. Việc đóng bảng wsx không ảnh hưởng đến quyết định khởi chạy của runner.

#### Điều kiện hiển thị trạng thái

| Nhãn | Điều kiện hiển thị |
| --- | --- |
| Chưa chạy | Dữ liệu xác nhận bước chưa bắt đầu, kể cả bước sau vị trí dừng. |
| Chờ khởi chạy | Runner đã tiếp nhận lượt chờ chỗ hoặc đã ghi nhận chuẩn bị mở phiên và chưa xác nhận phiên đang chạy. Khi đã dùng hết số phiên theo `max_sessions`, bảng nêu lý do chờ. |
| Đang chạy | Runner xác nhận phiên của bước đang hoạt động. |
| Đang kiểm tra | Runner đang xử lý gate và chưa có kết luận đã lưu cho lần kiểm tra hiện hành. |
| Chờ duyệt | Runner xác nhận đang ở bước duyệt. Nếu bản sửa đổi trượt gate, bảng ghi rõ cần gửi bản khác. |
| Chờ áp dụng quyết định | Runner đã nhận yêu cầu hợp lệ cho bản hiện hành và chưa xác nhận áp dụng. |
| Đã hoàn thành | Gate của bước AI đã đạt, quyết định duyệt đã áp dụng cho bước duyệt, hoặc runner xác nhận lượt đã kết thúc thành công. |
| Bị từ chối | Runner đã áp dụng quyết định từ chối. Bảng chỉ rõ bước duyệt tương ứng. |
| Đã bàn giao | Runner xác nhận đã bàn giao và ghi rõ bước cùng nguyên nhân. |
| Chưa xác định | Dữ liệu hiện có chưa đủ để xác nhận trạng thái của lượt, bước hoặc lần thử. Nếu có dữ liệu cũ, bảng trình bày riêng thời điểm xác nhận gần nhất. |

### Dữ liệu chính

- **Lượt chạy** Có tên hiển thị, mã, chế độ mẫu hoặc thật, workspace, môi trường, thư mục trạng thái, worktree thực thi nếu đã được xác định, lý do chờ nếu có và tiến trình đã xác nhận gần nhất.
- **Giai đoạn và bước** Giai đoạn nhóm các bước theo mục đích. Mỗi bước giữ vị trí trong workflow, trạng thái và lịch sử tương ứng.
- **Lần thử và lần kiểm tra** Lần thử thuộc một bước AI. Một lần thử có thể có nhiều lần kiểm tra. Kiểm tra bản sửa đổi liên kết với bản tương ứng dưới bước duyệt.
- **Bản duyệt** Gắn với bước duyệt và phiên bản đầu ra cụ thể. Có trạng thái hiệu lực, kết quả và quyết định tương ứng nếu đã được ghi nhận.

## Tiêu chí thành công

### Kết quả đo được

- **SC-001** Ít nhất 4/5 người thử, với workspace và dữ liệu mẫu đã chuẩn bị, tìm đúng hành động trong 30 giây ở mỗi tình huống gồm chưa thiết lập, sẵn sàng chạy, chờ duyệt và bàn giao. Ở tình huống chờ duyệt và bàn giao, họ đến được bản duyệt hoặc chi tiết bàn giao trong tối đa hai thao tác từ bảng wsx sau khi đã chọn lượt.
- **SC-002** Trong một lượt mẫu đi đủ sáu bước, thứ tự và trạng thái trên bảng khớp nguồn đã xác nhận. Trên môi trường nghiệm thu của 004, thay đổi được hiển thị trong vòng 5 giây kể từ khi trạng thái mới có thể đọc được khi bảng đang mở và kết nối bình thường. Các ca mất kết nối và đổi lượt có phản hồi muộn đều giữ đúng bối cảnh và nhãn dữ liệu.
- **SC-003** Trong cả năm ca gồm thử lại, kiểm tra lại gate, sửa bản duyệt đạt, sửa bản duyệt trượt và bàn giao do thiếu bằng chứng, người nghiệm thu tìm được đúng bước liên quan, kết quả đã ghi và việc cần làm tiếp nếu có. Số lần thử AI hiển thị khớp số phiên thử đã mở trong cả năm ca.
- **SC-004** Khi còn đủ chỗ cho hai phiên, hai cửa sổ khởi chạy cùng một tác vụ và tạo hai mã dễ đọc khác nhau trong cùng thư mục trạng thái. Quan sát được hai phiên chạy cùng lúc trong hai worktree riêng, mỗi lượt hiển thị đúng trạng thái và đầu ra của mình. Cả hai mở lại được từ danh sách gần đây sau khi khởi động lại. Một lượt cũ dùng UUID vẫn mở đúng từ mã gốc, và một lượt thiếu tên vẫn có nhãn để nhận diện.
- **SC-005** Với `max_sessions` bằng 1 và một phiên đang hoạt động, yêu cầu hợp lệ từ cửa sổ thứ hai tạo một lượt có mã riêng, hiển thị **Chờ khởi chạy** cùng lý do và mở được bằng cùng mã sau khi mở lại VS Code. Khi phiên đang chạy kết thúc và lượt chờ đủ điều kiện, runner tự mở đúng một phiên cho lượt chờ trong worktree riêng. Trong suốt ca kiểm tra, số phiên hoạt động không vượt quá 1.

## Giả định và phạm vi

- Phạm vi là extension wsx cho VS Code Desktop, kế thừa chế độ mẫu và thật của 004. Nghiệm thu giao diện dùng các lượt mẫu và dữ liệu đại diện. Điều kiện chạy thật áp dụng theo đặc tả 004.
- Phân cấp giai đoạn phục vụ điều hướng workflow Spec Kit hiện hành. Vòng lặp trong phạm vi là thử lại bước AI, kiểm tra lại gate và sửa bản tại điểm duyệt theo đặc tả 003. Phạm vi chạy đồng thời bao gồm hai lượt khởi chạy từ hai cửa sổ VS Code cho cùng một tác vụ và cùng thư mục trạng thái. Trình tự bên trong từng lượt tiếp tục theo đặc tả 003. Chỉnh sửa workflow và luồng tùy ý nằm ngoài phạm vi.
- **Chờ duyệt** biểu thị runner đang chờ quyết định của người phụ trách. Việc mở tài liệu không xác nhận ai đang xem.
- Mã dễ đọc áp dụng cho lượt mới được tạo qua extension, kể cả lượt chờ khởi chạy. UUID là mã định danh kỹ thuật có thể xuất hiện trong lượt cũ và thông tin truy vết. Lựa chọn định dạng mã chi tiết thuộc giai đoạn lập kế hoạch.
- Cách nộp bản sửa đổi hoặc bằng chứng phục hồi tiếp tục theo các thao tác đã có của 004. Extension đưa người dùng đến hướng dẫn đúng ngữ cảnh và hiển thị kết quả do runner xác nhận.

[Runner tuần tự 003](../003-wsx-sequential-runner/spec.md) · [Extension wsx 004](../004-wsx-extension/spec.md) · [Hiến chương wsx](../../.specify/memory/constitution.md)
