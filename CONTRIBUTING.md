# Contributing to FetchPilot

Thank you for helping improve FetchPilot. Please open an issue to discuss substantial changes before writing code. For feedback, contact [baghernia@gmail.com](mailto:baghernia@gmail.com?subject=FetchPilot%20contribution).

1. Fork the repository, clone your fork, and make a feature branch.
2. Create a Python 3.11+ virtual environment and install `requirements.txt`.
3. Keep changes focused. The three download engines and their settings should remain independent. Preserve database and partial-file compatibility or supply a migration and tests.
4. Run `python -m unittest discover -s tests -v` with a graphical display (Linux: `xvfb-run -a ...`). Add regression tests for new behavior. Prefer local HTTP fixtures and simulated downloads, not live public endpoints or account credentials.
5. Document user-visible changes, limitations and platform-specific behavior. Open a pull request describing what you tested.

Never commit account cookies, passwords, private URLs, proxy credentials, download data, databases or logs. Review `git status` before committing; `.gitignore` is a safeguard, not a guarantee. By submitting contributions, you agree to license them under the repository's MIT License. Be respectful and constructive.

For Windows executable builds and the single-folder development workflow, see [docs/BUILD_WINDOWS.md](docs/BUILD_WINDOWS.md).
