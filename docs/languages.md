# Language and configuration support

Workspace indexing can read and show line citations for Python, JavaScript, TypeScript, Go, Java, Rust, Kotlin, C#, Ruby, PHP, Swift, and common C/C++ source files. It also accepts Markdown, reStructuredText, shell and PowerShell scripts, SQL, Protocol Buffers, GraphQL, and common configuration formats such as YAML, JSON, TOML, XML, INI, and Terraform.

To inspect CI and deployment, look for `.github/workflows/*.yml`, `.github/workflows/*.yaml`, or the root `.gitlab-ci.yml`. Recognized build files include Dockerfile and Containerfile variants, Makefile, Jenkinsfile, `go.mod`, and `CMakeLists.txt`. An example question is “Which event triggers CI, and where does it run the tests?”

The static dependency graph and symbol-based chunking use Python. FastAPI routes and supported statically resolvable HTTP calls can appear as graph edges. Other accepted file types use overlapping text chunks with exact source lines. A repository can therefore have a searchable file tree even when its language does not produce dependency edges. Configuration files are indexed as text. GitHub Actions also has a read-only outline of selected events, job names and steps with source locations.

Indexing reads supported UTF-8 text within the existing archive, entry, repository, source, and file size limits. It skips common build artifacts and locks, symlinks, submodules, most hidden paths, and files flagged by filename or content heuristics. For CI workflows, it replaces recognized literal values on simple YAML assignments with `[redacted]` while preserving line numbers. It skips workflows with recognized sensitive entries that it cannot safely redact. These checks can miss secrets or exclude safe files. Verify that public source is safe to process before submitting it.

The historical evaluation scripts continue to use the original loader scope of Python, JavaScript, TypeScript, and Markdown by default. Use `load_repository(source, expanded=True)` to evaluate the workspace's wider corpus. Results from the original corpus do not measure accuracy on the added languages.
