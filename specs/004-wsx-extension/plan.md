# Kế hoạch triển khai 004 – Extension cài đặt và vận hành wsx

**Ngày** 2026-12-05  
**Nhánh hiện tại** `master`  
**Nhánh dự kiến chạy** `004-wsx-extension`  
**Đầu vào** [Đặc tả 004](spec.md)

## Tóm tắt

Extension VS Code Desktop cung cấp bảng wsx để cài hoặc kết nối CLI, chạy mẫu, khởi chạy tác vụ đã chuẩn bị, theo dõi bước và ngân sách, đọc bản đã qua gate, nộp quyết định có chữ ký và tiếp tục lượt bị gián đoạn. Bản thử nghiệm phân phối bằng gói `.vsix`. Windows cục bộ là host triển khai 004. Hồ sơ Windows thực thi thật là phần bổ sung cần nghiệm thu trước.

## Bối cảnh kỹ thuật

| Mục | Thiết kế |
| --- | --- |
| Ngôn ngữ | TypeScript cho extension, Python 3.12 trở lên cho CLI hiện tại. |
| Tích hợp | Tree View, Quick Pick, thông báo, trình đọc tài liệu và VS Code Task. Extension gọi chương trình với mảng đối số trên cùng host với wsx. |
| Lưu trữ | wsx giữ trạng thái, bằng chứng và khóa lượt. Extension lưu cấu hình kết nối, tham chiếu lượt và thời điểm đọc gần nhất trong vùng lưu trữ của VS Code. |
| Phụ thuộc | VS Code Desktop, Node/npm để build, Git, OpenSSH, Python. Luồng thật cần cơ chế cách ly Windows, Codex CLI và nguồn kiểm soát chi phí theo 003. |
| Hiệu năng | Mục tiêu phản ánh trạng thái mới trong 5 giây trên máy nghiệm thu. Bắt đầu với chu kỳ đọc 2 giây cho lượt đang theo dõi, tối đa một yêu cầu đọc cùng lúc mỗi lượt. |
| Kiểm thử | Kiểm tra Python hiện có và giao thức bổ sung, kiểm thử TypeScript, kiểm thử Extension Host, cài VSIX trên Windows và thử nghiệm Windows có chữ ký. |
| Giới hạn | Một lượt được chọn trong bảng ở mỗi workspace. Runner điều phối tuần tự trên một máy Windows. |

## Kiểm tra hiến chương

| Điều | Áp dụng trước và sau thiết kế |
| --- | --- |
| I – Runner điều phối | Extension gửi lệnh và hiển thị trạng thái. Runner sở hữu thứ tự, gate, phát hiện phiên treo, retry và giới hạn. |
| II – Adapter | Extension phụ thuộc hợp đồng CLI. Spec Kit tiếp tục được gọi qua adapter 003. |
| III – Tiếp tục | Mở lại dùng cùng định danh và checkpoint. Nút tiếp tục phát đúng lệnh `resume`. |
| IV – Quyền tối thiểu | Workspace Trust, nguồn cài được xác nhận, khóa riêng dùng ngoài extension, gate và công cụ kiểm tra bên ngoài worktree tác vụ. Runner xác minh hồ sơ và chữ ký. |
| V – Tiếng Việt | Giao diện chính, hướng dẫn và tài liệu nghiệm thu bằng tiếng Việt. |

Quyền chạy thật cần quyết định thử nghiệm riêng. Duyệt đặc tả và kế hoạch chỉ áp dụng cho đầu ra tương ứng. Tác vụ 004 dùng worktree sạch riêng và không dùng `depends_on`.

## Cấu trúc dự kiến

```text
specs/004-wsx-extension/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/extension-cli.md
└── checklists/requirements.md
extensions/vscode-wsx/
├── package.json
├── package-lock.json
├── src/
└── tests/
src/wsx/cli.py
tests/integration/
README.md
```

Đặt mã VS Code trong gói độc lập dưới `extensions/vscode-wsx/`. Bổ sung lệnh đọc snapshot tại CLI và tái sử dụng các lớp trạng thái, snapshot hiện có. Cập nhật README để người mới tìm được gói và hướng dẫn.

## Giai đoạn triển khai và điều kiện hoàn thành

| Thứ tự | Công việc | Điều kiện hoàn thành |
| --- | --- | --- |
| 1 | Xác nhận môi trường chạy và bộ kiểm tra. Tạo manifest extension, bảng wsx, lệnh kết nối, kiểm tra điều kiện, cài từ nguồn đã xác nhận và chạy fixture từ checkout mẫu. | Trên hồ sơ VS Code sạch ở Windows, cài được VSIX, kiểm tra được wsx và thấy lượt mẫu đầu tiên. Lỗi thiếu điều kiện có chỉ dẫn trực tiếp. |
| 2 | Tích hợp `start`, `status` và `resume`. Chọn tệp tác vụ, hiển thị tóm tắt, theo dõi trạng thái, ngân sách và bàn giao, mở lại lượt đã lưu hoặc theo mã. | Demo theo dõi được qua hai cửa sổ, reload và gián đoạn runner. Mã bận, mất kết nối và lỗi đầu vào có trạng thái riêng. |
| 3 | Thêm lệnh CLI đọc snapshot. Kết nối trình xem với đích duyệt, xuất yêu cầu, hướng dẫn ký, nộp chữ ký và theo dõi quyết định. | Kiểm thử hai điểm duyệt, chữ ký sai, snapshot lỗi, bản cũ, yêu cầu lặp và trường hợp người khác xử lý đích trong lúc chờ. |
| 4 | Chạy bộ hồi quy, đóng gói VSIX, cài thử trên môi trường sạch và đo tiêu chí sử dụng. Thử nghiệm một tác vụ nhỏ trên hồ sơ Windows đã được duyệt. | Có biên nhận gate, VSIX cài được, kết quả luồng mẫu và luồng thật trên Windows, cùng hướng dẫn cài đặt, vận hành và khôi phục. |

Giai đoạn 2 dùng kết nối của giai đoạn 1. Giai đoạn 3 dùng trạng thái và định danh của giai đoạn 2. Giai đoạn 4 nghiệm thu toàn bộ ba giai đoạn trước. Một lượt wsx 004 thực hiện các giai đoạn trong bước `implement` theo thứ tự công việc được sinh từ kế hoạch.

## Hồ sơ thực thi thật trên Windows

1. Xác minh sandbox Windows bằng tài khoản vận hành thường. Kiểm thử tiến trình con được tạo đầu ra trong vùng cấp quyền, bị chặn khi truy cập bí mật hoặc sửa gate và bản đã duyệt, bị chặn khi dùng mạng trực tiếp, và kết thúc cùng job khi hết hạn. Ưu tiên kiểm tra backend `elevated` của Codex trên Windows 10 trước khi chọn. [Tài liệu sandbox Windows của Codex](https://learn.chatgpt.com/docs/windows/windows-sandbox)
2. Bổ sung bộ giám sát Windows qua giao thức [Runner–Adapter 003](../003-wsx-sequential-runner/contracts/runner-adapter.md). Bộ giám sát cần lưu danh tính job và biên nhận bền vững, kiểm tra trạng thái khi runner khởi động lại, dừng toàn bộ cây tiến trình và đối chiếu tác động còn chờ. Mở phiên với bản sao worktree, đầu vào đã duyệt chỉ đọc và vùng ghi theo bước.
3. Cấp riêng kênh gọi mô hình có giới hạn theo job. Cưỡng chế số tiền có thể chi trước khi gửi yêu cầu và đối chiếu số đã sử dụng trước khi báo kết thúc. Lưu thông tin kiểm tra worker ngoài worktree. Dùng commit cơ sở kết hợp với snapshot chỉ đọc để chạy kiểm tra, với Node, TypeScript và phụ thuộc đã chuẩn bị từ nguồn tin cậy.
4. Đăng ký hồ sơ mới và xác minh `start`, `resume`, bàn giao, hai lượt duyệt và bốn gate trên một tác vụ thử Windows. Tạo quyết định `wsx-pilot` gắn hash của tác vụ, hồ sơ và workflow để người phụ trách ký. Giữ cấu hình và khóa ngoài repo, worktree và vùng agent có thể ghi.

## Cách dùng wsx để triển khai 004

1. Sau khi hồ sơ Windows đạt các phép thử trên, chuẩn bị worktree sạch và commit cơ sở. Đặt `feature_dir` là `specs/004-wsx-extension`, chọn hồ sơ Windows đã đăng ký và khai báo `max_retries`, `max_active_seconds`, `max_cost_microunits` và `currency` theo giới hạn đã duyệt. Đặt hợp đồng kiểm tra là `contracts/extension-cli.md`. [Hợp đồng CLI 003](../003-wsx-sequential-runner/contracts/cli.md)
2. Dùng `wsx --state-dir <state-dir> start --task <task-json> --run-id spec-004`. Theo dõi bằng `status --run spec-004`. Ở `review-spec` và `review-plan`, xuất yêu cầu bằng `request`, để người phụ trách ký `wsx-control`, rồi nộp bằng `submit`. Nếu cần khôi phục, dùng `resume` với cùng state-dir và run-id.
3. Khi runner báo `completed`, đối chiếu bốn gate, hai quyết định và các tiêu chí ở [hướng dẫn nghiệm thu](quickstart.md).

| Bước | Vùng ghi dự kiến |
| --- | --- |
| `specify` | `specs/004-wsx-extension/spec.md` |
| `plan` | `plan.md`, `research.md`, `data-model.md`, `quickstart.md` và `contracts/extension-cli.md` dưới thư mục 004. |
| `tasks` | `specs/004-wsx-extension/tasks.md` |
| `implement` | `extensions/vscode-wsx/`, `src/wsx/cli.py`, `src/wsx/snapshots.py`, `src/wsx/state.py`, `tests/integration/test_review_snapshot.py` và `README.md`. |

Chuẩn bị các thư mục cha cần thiết cho vùng ghi theo hướng dẫn 003. Trong `description`, ghi rõ phiên `specify` chỉ xuất `spec.md`. Checklist của bản nháp là tài liệu đối chiếu, vì gate `specify` của runner 003 chỉ nhận một tệp. Tệp sinh tự động như `node_modules/`, `dist/` và VSIX nằm ngoài manifest thay đổi.

**Khoanh vùng rủi ro triển khai**. Ưu tiên kiểm tra sớm ba điểm là worker chạy được bộ kiểm tra TypeScript, extension mở được đúng snapshot sau thay đổi worktree, và extension mở lại đúng lượt sau gián đoạn. Nếu worker chưa chạy được bộ kiểm tra đã đăng ký, khắc phục môi trường tin cậy trước khi xin duyệt thử nghiệm. Trường hợp đổi phạm vi hoặc hồ sơ sau khi ký phải lập lại quyết định tương ứng.

## Tài liệu thiết kế

- [Nghiên cứu và quyết định](research.md)
- [Mô hình dữ liệu](data-model.md)
- [Hợp đồng giao diện và CLI](contracts/extension-cli.md)
- [Hướng dẫn nghiệm thu](quickstart.md)
