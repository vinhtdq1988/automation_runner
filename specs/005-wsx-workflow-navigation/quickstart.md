# Hướng dẫn nghiệm thu 005

Các lệnh `configure-scheduler`, `dispatch`, `scheduler-status`, `enqueue`, `progress` và tùy chọn fixture `--session-seconds` dùng bản triển khai 005. Chạy ứng dụng VS Code Desktop và CLI trên cùng host thực thi. Dùng Python ≥ 3.12, Git, OpenSSH, Node ≥ 20 và VS Code ≥ 1.95. Dùng các thư mục thử nghiệm mới cho từng ca.

## 1. Chuẩn bị

1. Từ gốc repo, cài wsx vào môi trường ảo theo [hướng dẫn 003](../003-wsx-sequential-runner/quickstart.md) và chạy bộ kiểm tra runner. Ví dụ, sau khi kích hoạt môi trường ảo:

   ```powershell
   python -m pip install -e ".[test]"
   python -m pytest -q tests
   ```

2. Từ `extensions/vscode-wsx`, chạy các lệnh sau và cài VSIX vừa tạo vào VS Code Desktop. Dùng mục **Install from VSIX...** nếu lệnh `code` chưa có trong PATH.

   ```powershell
   npm ci
   npm run check
   npm test
   npm run test:host
   npm run package
   code --install-extension dist/vscode-wsx.vsix
   ```

3. Về gốc repo. Tạo fixture dùng chung cho hai cửa sổ, với mỗi phiên mô phỏng giữ trạng thái hoạt động trong 15 giây để quan sát. Bắt đầu với `max_sessions=2`.

   ```powershell
   $demoRoot = Join-Path (Join-Path $env:LOCALAPPDATA 'Temp') "wsx-005-$([guid]::NewGuid().ToString('N'))"
   python -m tests.fixtures.wsx_demo --root $demoRoot --scenario happy-path --session-seconds 15
   $stateDir = Join-Path $demoRoot 'state'
   $worktreeRoot = Join-Path $demoRoot 'worktrees'
   $taskFile = Join-Path $demoRoot 'task.json'
   wsx --state-dir $stateDir configure-scheduler --max-sessions 2 --worktree-root $worktreeRoot
   wsx --state-dir $stateDir dispatch
   ```

4. Giữ terminal chạy `dispatch` ở ngoài VS Code trong suốt ca. Mở hai cửa sổ VS Code cùng host với hai workspace tin cậy, rồi cấu hình cùng chương trình wsx, thư mục trạng thái và tệp tác vụ mẫu đã chuẩn bị. Ca mở lại dùng đúng workspace đã chọn. Dùng `progress` trong terminal khác để đối chiếu giao diện.

   ```powershell
   $demoRoot = Read-Host 'Đường dẫn thư mục fixture đã tạo ở bước 3'
   $stateDir = Join-Path $demoRoot 'state'
   $taskFile = Join-Path $demoRoot 'task.json'
   $runId = Read-Host 'Mã lượt đã lưu'
   wsx --state-dir $stateDir progress --run $runId
   ```

   Có thể thử riêng hợp đồng tiếp nhận trong terminal bằng `wsx --state-dir $stateDir enqueue --task $taskFile --request-id ([guid]::NewGuid().ToString())`. Dùng lại cùng mã yêu cầu để kiểm tra tính lặp an toàn. Dùng lượt riêng để thao tác CLI không chiếm slot của ca đang đo.

## 2. Điều hướng và tiến trình

1. **SC-001** Chuẩn bị bốn tình huống chưa thiết lập, sẵn sàng, chờ duyệt và bàn giao. Cho 5 người thử tìm hành động tiếp theo. Ghi thời gian và số thao tác sau khi chọn lượt. Đạt khi ít nhất 4/5 người tìm đúng hành động trong 30 giây ở mỗi tình huống. Người đạt tới bản duyệt hoặc chi tiết bàn giao trong tối đa hai thao tác. Thử thêm Restricted Mode và kiểm tra lệnh chạy bị chặn.
2. **SC-002** Chạy một lượt mẫu đủ sáu bước. Tại hai điểm duyệt, mở snapshot, xuất yêu cầu, ký và nộp theo [luồng ký 004](../004-wsx-extension/quickstart.md). Nếu fixture chạy nhanh, dùng điểm dừng có kiểm soát trước khi runner đọc inbox để quan sát **Chờ áp dụng quyết định**. So khớp thứ tự và trạng thái với `progress`. Ghi thời điểm trạng thái mới đọc được và thời điểm bảng cập nhật. Chênh lệch tối đa 5 giây khi kết nối bình thường.
3. **SC-002** Làm cho một lần đọc thất bại trong kiểm thử host và xác nhận bảng giữ bản đọc cuối, báo dữ liệu cũ cùng mốc xác nhận, đồng thời vô hiệu hóa thao tác cần đích hiện hành. Mô phỏng phản hồi bị giữ lại của lượt A rồi chuyển sang lượt B. Trả phản hồi A sau khi B hiển thị và xác minh B giữ nguyên. Lặp với hai phản hồi khác phiên bản của cùng lượt và với cùng mã trong hai thư mục trạng thái.
4. **SC-003** Dùng fixture và ca phục hồi tự động để kiểm tra năm tình huống trong bảng. Đối chiếu bước, kết quả và việc cần làm với lịch sử runner. Cả năm ca phải khớp số phiên AI đã mở.

| Ca | Kết quả cần thấy |
| --- | --- |
| Thử lại bước AI | Hai lần thử dưới đúng bước, kết quả từng lần, lý do đã lưu và dấu lần hiện hành. |
| Kiểm tra lại gate | Có lần kiểm tra mới. Số lần thử AI giữ nguyên. |
| Bản sửa đạt | Gate bản sửa chỉ ra bước AI nguồn. Bước duyệt giữ vị trí hiện hành. Bản mới có hiệu lực, bản cũ mở được từ snapshot lịch sử nếu còn dữ liệu. |
| Bản sửa trượt | Bước duyệt tiếp tục chờ. Runner chỉ cho gửi bản sửa tiếp và ghi kết luận. Thử nộp chữ ký của đích cũ và kiểm tra bảng yêu cầu tải lại. |
| Bàn giao thiếu bằng chứng | Bảng nêu lý do và bằng chứng cần bổ sung, giữ kết quả trước đó. Hành động tiếp tục tuân theo quyết định runner. |

## 3. Chạy đồng thời, xếp hàng và phục hồi

1. **SC-004** Với trần 2, khởi chạy cùng tệp tác vụ từ hai cửa sổ trong khoảng giữ phiên mô phỏng. Ghi hai mã, hai đường dẫn worktree và trạng thái hai phiên cùng lúc. Đối chiếu đầu ra, gate và chữ ký luôn mang đúng mã. Trong mỗi cửa sổ, mở lượt còn lại bằng mã và kiểm tra cả hai xuất hiện trong danh sách gần đây. Khởi động lại VS Code rồi kiểm tra danh sách và lựa chọn. Mở thêm một lượt do CLI cũ tạo bằng mã UUID và một lượt thiếu tên. Kiểm tra tên dự phòng và sao chép mã gốc.
2. **SC-005** Tạo fixture mới theo mục 1 với trần 1 và `--session-seconds 45` để có thời gian mở lại cửa sổ. Khởi chạy từ cửa sổ thứ nhất và đợi báo **Đang chạy**. Từ cửa sổ còn lại gửi cùng tác vụ. Ghi mã lượt thứ hai và kiểm tra nhãn **Chờ khởi chạy** cùng lý do. Reload cửa sổ thứ hai trong khi còn chờ và mở lại đúng mã, rồi đóng cả hai cửa sổ. Giữ `dispatch` chạy. Khi phiên đầu tiên kết thúc, đối chiếu từ terminal hoặc bản ghi fixture rằng lượt thứ hai tự mở đúng một phiên trong worktree riêng. Kiểm tra chuỗi biên nhận để xác nhận chưa từng có hơn một phiên hoạt động.
3. Dùng kiểm thử tích hợp để ngắt điều phối ở các mốc trước và sau cấp worktree, sau khi giữ slot, và sau khi supervisor mở phiên nhưng trước khi runner ghi biên nhận. Chạy lại `dispatch` và kiểm tra cùng lượt tiếp tục hoặc bàn giao có căn cứ. Đối chiếu rằng mỗi ý định chỉ mở một phiên, đường dẫn giữ nguyên và trần được bảo toàn. Kiểm tra đường CLI `start` và `resume` cùng dùng trần khi kho đã bật điều phối.
4. Dùng kho thử nghiệm chứa bản ghi 003/004 cho ca migration. Chuyển đổi khi writer cũ đã dừng và phiên cũ đã được xử lý hoặc đối chiếu. Kiểm tra lượt cũ, lịch sử, snapshot và tiếp tục theo đúng quyền. Đối chiếu ca worktree dở dang giữ nguyên dữ liệu để bàn giao.
5. Với trần 2 và hai slot còn giữ, gọi `configure-scheduler` với trần 1 và cùng thư mục cha worktree. Xác nhận mã thoát 2, lỗi `max_sessions_below_reserved` và cấu hình cũ còn hiệu lực. Sau khi còn tối đa một slot, hạ trần thành công. Trong kiểm thử tích hợp, cho thay đổi trần cạnh tranh với cấp slot. Kiểm tra thứ tự giao dịch giữ số slot trong trần đã lưu.
6. Trong kho đã cấu hình, xác nhận `scheduler-status` báo chưa sẵn sàng trước khi mở `dispatch`. Gửi yêu cầu từ bảng, ghi mã và kiểm tra hướng dẫn khôi phục điều phối. Mở `dispatch`, xác nhận cảnh báo mất sau khi có tín hiệu mới và cùng mã lượt được mở phiên. Trong kiểm thử tích hợp, mô phỏng tín hiệu hết hạn sau khi tiến trình dừng bất ngờ.
7. Trong kiểm thử tích hợp, để lượt A cần thử lại sau gate trượt và để lượt B giữ slot cuối trước khi A giữ được slot. Xác nhận A chờ ở cùng bước với số lần thử giữ nguyên. Khi B trả slot, A mở đúng một phiên thử mới nếu còn đủ quyền và giới hạn. Lặp ca với worker A bị gián đoạn trong lúc chờ để xác nhận cùng lượt và bước được phục hồi.

## 4. Chế độ thật

Chuẩn bị hồ sơ cách ly và kiểm tra chi phí theo [003](../003-wsx-sequential-runner/quickstart.md#thử-nghiệm-với-tác-vụ-thực-tế) và [004](../004-wsx-extension/quickstart.md). Dùng pilot v2 đúng cấu hình nguồn, hồ sơ, workflow và thư mục cấp worktree theo [hợp đồng 005](contracts/workflow-navigation.md#tiếp-nhận-và-điều-phối). Trên host đã nghiệm thu, thử cấp hai lượt được phê duyệt từ cùng tác vụ. Thử thu hồi hoặc thay đổi phê duyệt khi một lượt còn chờ, xác minh runner ghi bàn giao và không mở phiên cho lượt đó. Ghi phiên bản, host, hash VSIX, mã lượt, kết quả các phép thử và mốc thời gian dùng để đối chiếu SC-001 đến SC-005.

## 5. Nhật ký nghiệm thu ngày 2026-12-05 và 2026-12-06

Môi trường đóng gói và kiểm thử cục bộ gồm Windows 22H2 x64, build 19045, Python 3.12.16, Node 26.13.0, npm 11.20.0, Git 2.56.0.windows.4, OpenSSH 9.5p1 và VS Code 1.149.0.

Bộ `pytest` hoàn tất với 79 ca đạt và 3 ca cách ly Linux được bỏ qua trên Windows. Dùng `--basetemp` trỏ tới thư mục thử nghiệm mới vì môi trường chạy hạn chế quyền với thư mục tạm mặc định của pytest.

### T060 – Chuyển đổi kho và đóng gói

- CLI từ commit `8ed9cc4` tạo hai kho schema 0 với định dạng SQLite và snapshot mà 003/004 dùng. Dừng writer cũ tại bước chờ duyệt sau khi phiên AI đã kết thúc. `progress` của CLI mới đọc được cả hai lượt trước khi chuyển. `configure-scheduler` từ chối nếu thiếu `--legacy-writers-stopped`. Sau khi xác nhận, SQLite báo schema 1 và giữ mã lượt, bước cùng hash đích.
- Lượt `aae8b6f1-0687-4dd8-a423-4b70e6b2a1d9` giữ snapshot `review-spec` với 1 tệp. Lượt `c4fae678-739c-4bad-b616-054682ebca97` giữ snapshot `review-plan` với 5 tệp và mở được snapshot đặc tả đã duyệt bằng `--historical`. Kiểm tra bằng bản dữ liệu tương thích 004 do runner 003 tạo. Repo hiện có commit 003 để tái tạo dữ liệu.
- Khi gọi `resume` sau khi cưỡng bức dừng writer cũ, cả hai lượt bàn giao tại đúng bước với `missing_evidence` do thiếu mốc kết thúc hoạt động đã xác minh. Sau bàn giao vẫn đọc được snapshot lịch sử theo cùng mã và hash.
- `npm run check` đạt, `npm test` đạt 3 ca. `npm run package` tạo `extensions/vscode-wsx/dist/vscode-wsx.vsix`, bản `0.1.0`, 26.050 byte. SHA-256 `62690a5612e039b08b160602876e0455dfb1689b37f5ec2b0289448c52b6945b`. `vsce` báo cảnh báo thiếu tệp `LICENSE` và hoàn tất đóng gói.
- Cài VSIX vào hồ sơ VS Code riêng. Lệnh `--list-extensions --show-versions` xác nhận `wsx-internal.vscode-wsx@0.1.0`.

### T061 – Điều hướng, tiến trình và lịch sử

- **SC-001** Cây cấp lượt có thao tác trực tiếp tới bản duyệt hiện hành hoặc chi tiết bàn giao, mỗi đích một thao tác sau khi chọn lượt. Còn chờ phép đo với 5 người ở bốn tình huống để đối chiếu ngưỡng 30 giây và mốc 4/5 người.
- **SC-002 và SC-003** `test_progress.py` đạt 9 ca, bao gồm biên nhận phiên, gate, quyết định đang chờ và đã áp dụng, cùng dữ liệu cũ thiếu lịch sử. Các ca thử lại AI, kiểm tra lại gate, sửa đạt, sửa trượt và bàn giao thiếu bằng chứng đối chiếu lần thử với phiên đã mở. `test_review_snapshot.py` đạt 5 ca, bao gồm đọc bản lịch sử đúng lượt và từ chối bản sai hash hoặc đích đã đổi.
- Ngày 2026-12-06, `npm run test:host` đạt ở cả workspace tin cậy và Restricted Mode khi chạy độc lập trên VSIX `0.1.0`. Lượt `sample-01` hoàn tất đủ sáu bước ở checkpoint `704`, với hai quyết định duyệt. Từ lúc CLI xác nhận trạng thái chờ duyệt đến lúc bộ quan sát của bảng nhận được là 418 ms ở đặc tả và 536 ms ở kế hoạch. Bộ kiểm thử cũng kiểm tra mất kết nối, phản hồi đến muộn, snapshot lịch sử, đổi đích trước khi nộp chữ ký và chặn lệnh chạy trong Restricted Mode.
- Bộ kiểm thử danh sách gần đây chờ bản đọc xác nhận đúng lượt trước khi kiểm tra mục đã lưu. Thời hạn cho toàn bộ tiến trình host được tăng lên 240 giây vì một lần chạy trước ghi kết quả thành công sau giới hạn 150 giây. Giới hạn 2 giây của mỗi lần đọc và ngưỡng 5 giây để nghiệm thu cập nhật vẫn được kiểm tra.

### T062 – Đồng thời, hàng chờ và chế độ thật

- **SC-004, phần runner** Hai client CLI gửi cùng tác vụ với trần 2. Cả hai lượt được quan sát ở `running`. Hai khoảng giữ slot giao nhau 3,157 giây. Đầu ra, gate, đích duyệt và quyết định được đối chiếu riêng theo mã lượt.
- **SC-005, phần runner** Với trần 1, lượt thứ hai được lưu ở `waiting_for_slot` với lý do `max_sessions`. `dispatch` tự mở đúng một phiên cho cùng mã sau khi lượt đầu trả slot. Hai khoảng giữ slot không giao nhau.

| Ca | Mã lượt | Mã phiên | Worktree tương đối với fixture | Giữ slot theo giờ UTC+7 |
| --- | --- | --- | --- | --- |
| Trần 2 | `cap-nhat-bao-cao-01` | `session-3411281b57b64c1b9ee96f4b873adb80` | `worktrees/cap-nhat-bao-cao-01` | 15:46:56.318–15:47:03.872 |
| Trần 2 | `cap-nhat-bao-cao-02` | `session-8825278cc56b4787895f8cacf547b817` | `worktrees/cap-nhat-bao-cao-02` | 15:47:00.715–15:47:04.493 |
| Trần 1 | `sample-01` | `session-09d9c3a9ab1c4a1c8165fc9b134413eb` | `worktrees/sample-01` | 15:46:38.302–15:46:41.395 |
| Trần 1 | `sample-02` | `session-5f87e3ac3a7a425bae77afa1a056faf7` | `worktrees/sample-02` | 15:46:45.620–15:46:47.168 |

- Dùng khóa fixture và tệp pilot v2 đã ký để kiểm tra bộ xác minh cục bộ. Chữ ký namespace `wsx-pilot` được chấp nhận. Chữ ký bằng `wsx-control` và trường hợp gỡ tệp chữ ký đều bị từ chối.

Ngày 2026-12-06, chạy bộ điều khiển tự động trong hai cửa sổ VS Code Desktop với hai hồ sơ và hai workspace tin cậy. Cả hai dùng mô-đun từ VSIX `0.1.0`, cùng fixture và cùng kho trạng thái trong mỗi ca. Bộ điều khiển dùng `workspaceState` của VS Code và đóng cửa sổ bằng lệnh của VS Code để kiểm tra lưu và khôi phục lựa chọn. Dữ liệu ca nằm dưới `%LOCALAPPDATA%/Temp/wsx-two-windows-4uppnel8`.

- **SC-004, hai cửa sổ** Cả hai lượt ở `running` trong worktree riêng. Mỗi cửa sổ mở lượt của cửa sổ kia theo mã. Sau khi khởi động lại, cả hai workspace khôi phục lựa chọn đã lưu, thấy cả hai mã trong danh sách gần đây và mở lại được lượt đã khởi chạy ban đầu. Ca VS Code host cũng xác nhận mở bằng UUID cũ và nhãn dự phòng cho lượt thiếu tên.
- **SC-005, hai cửa sổ** Cửa sổ thứ hai thấy `sample-02` chờ với lý do `max_sessions` và giữ cùng mã sau khi mở lại. Sau khi cả hai cửa sổ đóng, kết thúc phiên mô phỏng thứ nhất. `dispatch` mở đúng một phiên cho `sample-02` khoảng 3,321 giây sau khi slot trước được trả. Hai khoảng giữ slot không giao nhau.

| Ca | Mã lượt | Mã phiên | Worktree tương đối với thư mục thử | Giữ slot theo giờ UTC+7 |
| --- | --- | --- | --- | --- |
| Trần 2 | `sample-01` | `session-d95a5f38bc5845d3ba9123a69ce534c7` | `cap-2/worktrees/sample-01` | 06:18:35.637–06:19:29.121 |
| Trần 2 | `sample-02` | `session-ee39af989a8f4c4a96638402fe724315` | `cap-2/worktrees/sample-02` | 06:18:42.968–06:19:29.157 |
| Trần 1 | `sample-01` | `session-f571d9ad8b89409fbf79205f8e9004ad` | `cap-1/worktrees/sample-01` | 06:20:01.840–06:20:35.911 |
| Trần 1 | `sample-02` | `session-bc397c18851f4ce2bb99e072ceaffe85` | `cap-1/worktrees/sample-02` | 06:20:39.232–06:20:41.048 |

Còn chờ chạy hai lượt thật và thu hồi pilot khi một lượt đang chờ trên host `codex-linux` với hồ sơ thực thi và phê duyệt của người phụ trách.
