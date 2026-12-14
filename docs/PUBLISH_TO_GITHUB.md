# Publish FetchPilot to GitHub

1. Review the MIT license and confirm you want to publish under it. Change the copyright holder if desired. The contact email is intentionally public, both in source and the GUI. Consider spam exposure before publishing. The repository name, trademarks and package-name availability have not been verified.
2. Create a new **Public** repository at https://github.com/new, named `FetchPilot` (or an available variant). Do not initialize it with another README, license or gitignore if you plan to push this existing tree.
3. Extract the archive and open the `FetchPilot` directory, which contains `README.md`, `app.py`, `.github/`, etc. Use this clean source directory rather than your working installation with personal downloads or databases. Install Git if needed and authenticate using Git Credential Manager, GitHub CLI or SSH; never include a token in a committed file.
4. Run the following in a terminal in the extracted directory. Replace `YOUR_USERNAME` with your real GitHub username.

```sh
git init -b main
git add .
git status --short
git diff --cached --stat
git commit -m "Initial public release of FetchPilot 2.3.3"
git remote add origin https://github.com/YOUR_USERNAME/FetchPilot.git
git push -u origin main
```

If Git requests your identity, configure your preferred name and GitHub-provided no-reply address, or another address you choose to publish. Inspect staged content before committing. A Git ignore file does not prevent already-tracked secrets from being published.

5. Check the README, license and Actions tab on GitHub. The provided workflow is configured but only runs on GitHub after publication. If desired, tag and publish a source release after verifying CI:

```sh
git tag -a v2.3.3 -m "FetchPilot 2.3.3"
git push origin v2.3.3
```

Then use GitHub's Releases page to create a release from the tag. A prebuilt EXE is not included. Suggested repository description: `Universal download manager for YouTube videos, HTTP files and offline website archives, with resumable queues, proxies and weekly schedules.` Suggested topics: `python`, `tkinter`, `download-manager`, `yt-dlp`, `website-mirroring`, `offline`, `windows`.

Official guide: https://docs.github.com/en/migrations/importing-source-code/using-the-command-line-to-import-source-code/adding-locally-hosted-code-to-github
