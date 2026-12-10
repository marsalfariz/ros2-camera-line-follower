# GitHub workflow

Clone the project, then switch to a branch for updates:

```bash
git clone https://github.com/marsalfariz/ros2-camera-line-follower.git
cd ros2-camera-line-follower
git switch -c update-line-follower
```

Run the checks relevant to your change. For controller changes, run the
[offline camera-model checks](VALIDATION.md#offline-checks). For launcher
or simulation changes, run the corresponding [verification mode](SETUP.md)
on the target platform.

Use `git status --short` and `git diff` to review changes. Stage the source
files and documentation you changed, then commit and push your branch.
Open a pull request and state which tests you ran and their outcomes.

Each run writes its logs and generated evidence to an ignored `evidence/`
directory. To share a specific run, attach the selected evidence to the
course submission or the related pull request.
