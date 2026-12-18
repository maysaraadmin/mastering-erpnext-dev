# Visual Diagrams

Diagrams for concepts covered in the book. Each file has a text (ASCII) version, a
Mermaid version that renders on GitHub and in most Markdown viewers, and a short explanation.

| File | Shows | Used in |
|------|-------|---------|
| `erpnext_architecture.md` | The processes of a production bench (nginx, gunicorn, socketio, Redis, RQ workers, scheduler, MariaDB) and the path of a request | Chapters 39, 44 |
| `document_lifecycle.md` | docstatus 0/1/2 and the exact hook order for insert, save, submit, cancel and delete | Chapter 5 |
| `performance_optimization.md` | Where each tuning technique applies along the request path, and the order to work in | Chapters 16, 42 |
| `sap_integration.md` | An outbound/inbound integration pattern with background jobs, Integration Request logging and retries | Chapter 35 |

## Contributing

When adding a diagram:

1. Add the file here and a row to the table above. Do not list files that do not exist.
2. Include both an ASCII and a Mermaid version.
3. Check every name in the diagram (hooks, commands, config keys) against the Frappe source for the version the book targets.
