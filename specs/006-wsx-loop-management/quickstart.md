# Hướng dẫn nghiệm thu 006

Thực hiện sau khi CLI và VSIX đã có chức năng 006. Chuẩn bị Python ≥ 3.12, Git, OpenSSH, Node ≥ 20, VS Code Desktop ≥ 1.95 và hai cửa sổ có workspace tin cậy. Chạy ca mẫu với kho trạng thái mới. Lưu mã spec, tác vụ, kế hoạch và lượt cùng các bản đọc tiến trình có liên quan.

## 1. Chuẩn bị môi trường

1. Từ gốc repo, dùng môi trường ảo theo [hướng dẫn 003](../003-wsx-sequential-runner/quickstart.md), cài runner và chạy kiểm thử.

   ```powershell
   python -m pip install -e ".[test]"
   $pytestRoot = Join-Path ([IO.Path]::GetTempPath()) "wsx-pytest-$([guid]::NewGuid().ToString('N'))"
   python -m pytest -q --basetemp $pytestRoot tests
   ```

2. Từ `extensions/vscode-wsx`, kiểm tra và cài extension. Dùng **Install from VSIX...** nếu lệnh `code` chưa có trong PATH.

   ```powershell
   npm ci
   npm run check
   npm test
   npm run test:host
   npm run package
   code --install-extension dist/vscode-wsx.vsix
   ```

3. Từ gốc repo, tạo fixture có phiên mẫu đủ lâu để thao tác. Giữ `dispatch` chạy trong terminal riêng. Dùng trần 1 cho ca hàng chờ, trần 2 cho ca chạy song song.

   ```powershell
   $demoRoot = Join-Path ([IO.Path]::GetTempPath()) "wsx-006-$([guid]::NewGuid().ToString('N'))"
   python -m tests.fixtures.wsx_demo --root $demoRoot --scenario happy-path --session-seconds 45
   $stateDir = Join-Path $demoRoot 'state'
   $worktreeRoot = Join-Path $demoRoot 'worktrees'
   $taskFile = Join-Path $demoRoot 'task.json'
   wsx --state-dir $stateDir configure-scheduler --max-sessions 1 --worktree-root $worktreeRoot
   wsx --state-dir $stateDir dispatch
   ```

4. Mở bảng wsx trong hai cửa sổ. Với ca điều khiển đồng thời, cấu hình cùng workspace, host và `state_dir`. Với ca trùng tên khác workspace, chuẩn bị fixture riêng và đặt cùng tên mục. Dùng terminal lệnh khác để đối chiếu đích. Cú pháp thao tác theo [hợp đồng 006](contracts/loop-management.md).

   ```powershell
   $stateDir = Read-Host 'Đường dẫn tuyệt đối đến kho trạng thái'
   $workspace = Read-Host 'Đường dẫn repo của fixture'
   wsx --state-dir $stateDir catalog-list --workspace $workspace --mode sample
   $runId = Read-Host 'Mã lượt cần đối chiếu'
   wsx --state-dir $stateDir progress --run $runId --format-version 2
   ```

5. Dùng các kịch bản fixture 006 sau khi triển khai. Dựng mỗi ca trong một thư mục mới bằng lệnh dưới đây, rồi cấu hình và mở `dispatch` như bước 3 cho thư mục đó. Fixture trả đường dẫn nguồn spec nếu có và hướng dẫn điều khiển điểm đồng bộ nếu ca cần chờ gate hoặc ranh giới mở phiên.

   ```powershell
   $scenario = Read-Host 'Kịch bản fixture'
   $caseRoot = Join-Path ([IO.Path]::GetTempPath()) "wsx-006-$scenario-$([guid]::NewGuid().ToString('N'))"
   python -m tests.fixtures.wsx_demo --root $caseRoot --scenario $scenario --session-seconds 45
   ```

   | Kịch bản | Dữ liệu và điều kiện |
   | --- | --- |
   | `existing-spec` | Commit cơ sở chứa spec hợp lệ tại đường dẫn nguồn, đích tài liệu trống. |
   | `destination-conflict` | Commit cơ sở chứa spec nguồn và một đầu ra kế hoạch có sẵn tại đích. Fixture trả hai cấu hình cùng nguồn và commit, với `feature_dir` ban đầu có xung đột và `feature_dir` thay thế còn trống. |
   | `retry-once` | Gate trượt một lần rồi đạt, với giới hạn đủ cho một phiên thử lại. |
   | `stop-boundaries` | Có điểm đồng bộ tại ranh giới mở phiên và tại gate đang chạy, cùng hướng dẫn nhả điểm chờ. |

### Kết quả ban đầu của T001

- Môi trường Windows dùng runner `wsx 0.1.0`, Python `3.12.16`, pytest `9.2.0`, Git `2.56.0.windows.4` và OpenSSH `9.5p1`.
- `pytest -q tests` chạy với thư mục tạm trong workspace cho kết quả 67 đạt, 3 bỏ qua, 9 thất bại và 3 lỗi thiết lập. Cả 12 ca chưa đạt thuộc bộ điều phối vì thư mục tạm nằm trong worktree Git của dự án. Thư mục tạm mặc định của pytest bị Windows từ chối truy cập.
- Extension `0.1.0` dùng Node `26.13.0`, npm `11.20.0` và VS Code Desktop `1.149.0`. `npm run check` đạt, `npm test` đạt 3/3 ca và `npm run package` tạo được VSIX.
- `npm run test:host` dừng khi mở VS Code vì sandbox của Electron thiếu quyền đọc thư mục cài đặt. Các ca Extension Host ở workspace tin cậy và hạn chế, thao tác cài VSIX và nghiệm thu bằng hai cửa sổ cần VS Code Desktop hoạt động trên host kiểm thử.

## 2. Danh mục và kế hoạch

1. **SC-001** Tạo hai spec trùng tên ở hai workspace và một spec có hai liên kết tác vụ. Chạy ít nhất một tác vụ. Cho 5 người tìm theo tên hoặc mã, lọc theo trạng thái rồi mở đúng spec, tác vụ và lượt. Đạt khi ít nhất 4/5 người hoàn thành trong 30 giây. Ghi workspace, mã mục, mã lượt và thời gian của từng người.
2. **SC-001** Từ bảng wsx, đổi tên hiển thị của spec, đổi tên hiển thị của tác vụ, rồi cập nhật liên kết tác vụ. Sau mỗi thao tác, tải lại bảng, mở lượt cũ và đối chiếu đầu vào, kế hoạch cùng mã gốc. Lưu trữ rồi khôi phục mục đã kết thúc. Thử lưu trữ spec và tác vụ có lượt đã dừng, xác nhận runner trả đúng danh sách mã đang chặn. Thử đổi vị trí hoặc hạ quyền đọc tệp nguồn. Bảng cần báo liên kết lỗi và giữ lịch sử còn truy cập được.
3. **SC-002** Mở và lưu kế hoạch của tác vụ hợp lệ rồi tải lại bảng. Xác nhận đủ sáu bước, hai điểm duyệt, đầu ra, nhánh thử lại hoặc bàn giao và đủ ba giới hạn. Sửa một trường cấu hình tác vụ ảnh hưởng thực thi sau khi xác nhận kế hoạch cũ. Bấm **Chạy**, kiểm tra runner chặn bản cũ và yêu cầu xác nhận bản mới. Thay đổi tên hiển thị sau khi xác nhận để đối chiếu rằng bản kế hoạch vẫn dùng đúng đầu vào.
4. **SC-002** Dùng `existing-spec` và `destination-conflict`. Xác minh bản xem trước ghi đúng commit, hash, đường dẫn nguồn và đích. Với ca đích trống, mở snapshot `review-spec` và đối chiếu hash tệp nguồn. Với ca xung đột có sẵn, ghi hash tệp trước và sau, xác nhận runner nêu đích bị chặn và có 0 lần ghi đè. Chọn cấu hình có đích thay thế mà fixture trả về, lập và xác nhận kế hoạch mới rồi chạy qua các điểm duyệt. Xác nhận lượt hoàn tất và chỉ ghi các đầu ra tài liệu của lượt vào đích thay thế.
5. **SC-002** Chạy T025 với đích trống lúc xác nhận kế hoạch và tiếp nhận lượt. Dùng hai điểm đồng bộ để tạo tệp xung đột trước kiểm tra công bố cuối và sau kiểm tra nhưng trước thao tác ghi mới có điều kiện. Xác nhận runner báo `destination_conflict` đúng đích, hash tệp giữ nguyên, không có biên nhận công bố thành công và không mở gate.
6. **SC-002** Trong T025, ngắt worker sau khi một tệp đã được ghi trong nhóm tài liệu và trước biên nhận công bố cuối. Chạy lại `dispatch`. Với biến thể còn đúng đích, runner phải hoàn tất phần còn thiếu, giữ tệp đã ghi và mở đúng một gate. Với biến thể có đích còn lại bị xung đột, runner phải giữ cả tệp đã ghi và tệp xung đột, lưu bằng chứng và bàn giao trước gate. Chạy ca Linux xác nhận bản sửa thuộc lượt được công bố dưới quyền ghi riêng, còn hồ sơ chưa chứng minh được quyền đó bị chặn trước khi ghi.

## 3. Sơ đồ và bản duyệt

1. **SC-003** Dùng `happy-path` để xem gate đạt, `retry-once` để xem gate trượt rồi đạt và các ca trong [hướng dẫn 005](../005-wsx-workflow-navigation/quickstart.md) để kiểm tra bản sửa và bàn giao. Từ sơ đồ, mở lần kiểm tra, kiểm tra kết quả, quyết định, lý do và đúng bằng chứng. So số lần thử AI với biên nhận phiên. Kiểm tra lại gate hoặc duyệt bản sửa chỉ tăng lịch sử kiểm tra hoặc duyệt.
2. **SC-003** Tại hai điểm duyệt, mở snapshot và dùng [luồng ký 004](../004-wsx-extension/quickstart.md). Với bản kế hoạch bị thay bởi bản sửa, chỉ bản hiện hành có thao tác duyệt. Thử mở bản cũ qua lịch sử và gửi yêu cầu duyệt với digest cũ để xác nhận CLI yêu cầu làm mới.

## 4. Dừng, tiếp tục và phục hồi

1. **SC-004** Lặp ca dừng ở bốn vị trí: chờ slot, đang chạy, đang chạy gate và chờ duyệt. Dùng `stop-boundaries` để giữ gate hoặc ranh giới mở phiên. Ghi bản đọc trước yêu cầu, biên nhận dừng, mốc đã xác nhận và bản đọc sau tiếp tục. Khi runner đang đối chiếu, bảng hiển thị **Đang dừng**. Khi đủ bằng chứng, bảng hiển thị **Đã dừng**. Giữa hai lần tiếp nhận dừng và tiếp tục, đếm được 0 phiên mới và 0 lần chuyển bước của lượt đã chọn. So mốc và mức giới hạn trước và sau một khoảng chờ ở **Đã dừng**. Thời gian chờ này phải được loại trừ. Lượt thuộc spec khác vẫn tiến theo lịch của chính nó.
2. **SC-004** Chạy các ca tích hợp T037. Dùng điểm đồng bộ để thử lệnh dừng sát lúc một phiên hoặc gate hoàn tất và sát lúc nhận quyết định duyệt. Cho worker bị gián đoạn lúc đang cấp worktree hoặc đang dừng rồi chạy lại `dispatch`. Đối chiếu thứ tự sự kiện, số phiên và bước, biên nhận và mốc phục hồi. Quyết định đã áp dụng hợp lệ giữ nguyên. Bản duyệt chưa có hiệu lực vẫn phải được xử lý theo luồng duyệt. Ca thiếu bằng chứng phải bàn giao, và phục hồi cần bằng chứng có thẩm quyền.
3. **SC-005** Cho một lượt giữ slot duy nhất để thử **Chạy** và **Tiếp tục** từ cửa sổ còn lại. Theo dõi cùng mã về hàng chờ rồi chỉ mở một phiên khi có slot và đủ điều kiện. Làm mất phản hồi của yêu cầu đã được runner lưu. Gửi lại với cùng mã, đối chiếu cùng biên nhận và số phiên. Sau đó gửi **Dừng** và **Tiếp tục** gần nhau từ hai cửa sổ. Yêu cầu lỗi thời phải trả lý do cùng trạng thái hiện hành.
4. **SC-005** Làm mất kết nối khi đang dừng hoặc tiếp tục. Kiểm tra bảng đánh dấu dữ liệu cũ, hiển thị mốc đọc gần nhất nếu có và khóa nút phụ thuộc trạng thái. Mở lại VS Code, đọc đúng lượt và đối chiếu yêu cầu đã được lưu. Sau khi nâng cấp bản sao kho 003/004 và 005 theo mục 5, mở lượt bằng mã gốc rồi gắn vào spec sau khi xác minh ngữ cảnh. Xác nhận sơ đồ báo phần lịch sử thiếu và giữ được snapshot lịch sử còn hợp lệ.
5. **SC-005** Trong ca tích hợp T037, cho hai cửa sổ cùng đọc một lượt. Giữ bản đọc cũ ở cửa sổ thứ nhất và quan sát runner tự chuyển bước ở cửa sổ thứ hai. Từ bản đọc cũ, gửi **Dừng** bằng mã yêu cầu mới. Lặp lại với ca đổi đích duyệt. Trong cả hai ca, phiên bản quan sát phải tăng, yêu cầu trả `stale_revision` cùng lý do và trạng thái hiện hành, và lượt không đổi trạng thái do yêu cầu đó.
6. **SC-004** Trong T037, giữ phiên chưa xác minh sau khi runner chấp nhận dừng. Gửi `continue` với phiên bản hiện hành, xác nhận `blocked` và `stop_in_progress`, trạng thái vẫn là **Đang dừng** và slot còn giữ. Sau khi có mốc dừng, phát lại cùng yêu cầu để kiểm tra biên nhận gốc. Đọc lại và gửi yêu cầu có mã mới để tiếp tục cùng lượt. Thử riêng trần thời gian và chi phí khi bằng chứng vẫn thiếu. Xác nhận lượt bàn giao đúng lý do, không có mốc dừng, và khởi động lại không trả slot cho tới khi runner có bằng chứng phiên đã kết thúc hoặc chưa từng mở.

## 5. Nâng cấp kho cũ và kiểm tra tương thích

1. Với từng bản sao kho schema 0 và 1, ghi mã lượt, trạng thái, snapshot lịch sử, biên nhận và dữ liệu slot trước khi nâng cấp. Khi có slot chưa xác minh, dùng quy trình đối chiếu của [005](../005-wsx-workflow-navigation/quickstart.md). Dừng `dispatch`, worker ghi kho và CLI cũ trước khi xác nhận.
2. Dùng CLI 006 để thử lệnh ghi trên kho cũ và gọi lệnh nâng cấp khi thiếu cờ. Xác nhận mã thoát `2`, lý do theo hợp đồng và dữ liệu giữ nguyên. Các biến thể kho bận, thiếu bằng chứng và lỗi giữa giao dịch chạy qua T003 trên bản sao riêng.
3. Khi đã đủ điều kiện trên bản sao, chạy lệnh sau. Chạy lần thứ hai để xác nhận kết quả trên schema 2. Nếu giao dịch lỗi, xác nhận kho còn ở phiên bản cũ, xử lý nguyên nhân rồi chạy lại cùng lệnh.

   ```powershell
   wsx --state-dir $stateDir migrate-state --legacy-writers-stopped
   ```

4. Đối chiếu mã lượt, snapshot, biên nhận và dữ liệu slot trước và sau. Xác nhận `progress` mặc định và `enqueue --task` trên kho đã nâng cấp vẫn trả schema phản hồi 1 theo hợp đồng 005. Thử `progress --format-version 2` và kiểm tra trường bổ sung, gồm `null` hoặc nhãn thiếu lịch sử cho lượt cũ.

## 6. Ba khung trong bảng wsx

1. **SC-006** Mở workspace mẫu mới, thiết lập một lần qua **Cài đặt**, rồi đóng và mở lại cùng workspace trên cùng host. Kiểm tra kết nối đã lưu và chạy tác vụ qua **Vận hành**. Gọi **Thiết lập wsx** lần nữa để kiểm tra lệnh chỉ mở khung **Cài đặt**. Mở **Đổi thiết lập wsx**, hủy thao tác và kiểm tra cấu hình đang dùng giữ nguyên.
2. **SC-006** Mở hai lượt trong workspace. Khi đang theo dõi lượt thứ hai, xác nhận **Lịch sử vận hành** vẫn hiển thị lượt thứ nhất. Chọn lượt thứ nhất và đối chiếu mã, kho và tiến trình trong **Vận hành**. Dùng **Mở lượt theo mã** để mở một lượt khác trong kho đang kết nối và kiểm tra mã gốc.

## 7. Chế độ thật

Trên host Linux đã nghiệm thu, dùng hồ sơ cách ly và pilot v2 theo [003](../003-wsx-sequential-runner/quickstart.md) và [005](../005-wsx-workflow-navigation/contracts/workflow-navigation.md). Xác nhận người phụ trách đã cấp quyền cho cấu hình và commit dùng trong ca. Dừng rồi tiếp tục lượt trong worktree riêng, đối chiếu biên nhận dừng, slot, chi phí và quyền. Thử ca quyền đã đổi khi lượt đang dừng, rồi xác nhận runner báo điều kiện cần xử lý trước khi mở phiên. Ghi phiên bản CLI, VSIX, hồ sơ thực thi và kết quả cùng báo cáo SC-001 đến SC-006.

## 8. Kết quả T040 ngày 2026-12-06

- Windows dùng CLI `wsx 0.1.0`, Python `3.12.16`, pytest `9.2.0`, Git `2.56.0.windows.4`, Node `26.13.0` và npm `11.20.0`.
- Lần chạy hồi quy toàn bộ có 98 ca đạt, 5 ca bỏ qua trên Windows và 1 ca hết thời gian chờ khi chạy với đích thay thế của T025. Khi chẩn đoán, đường dẫn dài làm fixture lỗi lúc tạo tệp tạm cho biên nhận gate. Sau khi rút ngắn tên tệp tạm trong cùng thư mục, ca đích thay thế đạt khi chạy riêng.
- T003 đạt 6/6 ca. Kho schema 0 và schema 1 đều nâng cấp lên schema 2, bảo toàn các bản đọc v1. Các ca thiếu xác nhận, kho bận, phiên chưa đối chiếu và giao dịch lỗi đều giữ dữ liệu để chạy lại.
- `npm run check` đạt. `npm test` đạt 6/6 ca. Kiểm tra mô phỏng extension xác nhận yêu cầu dừng được phát lại với nguyên mã và phiên bản sau khi mở lại.
- `npm run package` tạo `extensions/vscode-wsx/dist/vscode-wsx.vsix` phiên bản `0.1.0`. SHA-256 là `0821db607c2b391417e066e1ea95fb09917ccf9b2c25905c0fbd8b2f1e68285e`.
- `npm run test:host` dừng khi khởi động Electron. VS Code Desktop `1.149.0` báo mã `2147483651` vì sandbox thiếu quyền đọc thư mục cài đặt. Bản sao kiểm thử có quyền đọc trong workspace dừng khi renderer báo `launch-failed`.

| Tiêu chí | Kết quả tự động hoặc mô phỏng | Còn chờ xác minh |
| --- | --- | --- |
| SC-001 | CLI phân biệt hai spec cùng tên ở hai workspace, tìm theo mã lượt, giữ liên kết khi đổi tên và lưu trữ hoặc khôi phục mục đã kết thúc. Lưu trữ mục đang chạy trả đúng mã lượt chặn. | Đo 4/5 người tìm và mở đúng mục trong 30 giây trên VS Code Desktop. |
| SC-002 | T025 đạt 6 ca Windows qua lần hồi quy và lần chạy lại ca đích thay thế. Hai ranh giới ghi giữ nguyên tệp xung đột. Ca chạy lại dùng đích mới đã xác nhận, hoàn tất lượt và giữ nguyên đích ban đầu. | Đối chiếu bản xem trước và snapshot bằng VS Code Desktop. Thử quyền công bố của hồ sơ Linux được phê duyệt. |
| SC-003 | Fixture `retry-once` dùng hai lần thử cho bước đặc tả. Tiến trình v2 trả quyết định thử lại rồi chờ duyệt, và CLI mở được đúng nhật ký gate. | Mở sơ đồ, điều hướng bàn phím và mở bằng chứng trong Extension Host. |
| SC-004 | T037 đạt 9 ca khi chạy theo nhóm. Có ca chờ slot, ranh giới mở phiên, phiên và gate sắp kết thúc, điểm duyệt, gián đoạn cấp worktree và hai giới hạn. | Đối chiếu phiên, slot, chi phí và điều kiện đổi quyền trên host Linux có pilot được phê duyệt. |
| SC-005 | Ca hai bản quan sát cho thấy yêu cầu cũ trả `stale_revision` khi bước hoặc đích duyệt đổi. Ca mất phản hồi xác nhận biên nhận gốc và quan sát hiện hành được giữ riêng. Kiểm thử nâng cấp đã chạy với cả schema 0 và 1. | Lặp ca bằng hai cửa sổ VS Code Desktop và trên bản sao kho của người vận hành. |
| SC-006 | Kiểm tra định kiểu, đóng gói và mô phỏng khôi phục lựa chọn trong extension. | Cài VSIX và nghiệm thu ba khung **Cài đặt**, **Vận hành**, **Lịch sử vận hành** trong workspace tin cậy và hạn chế. |
