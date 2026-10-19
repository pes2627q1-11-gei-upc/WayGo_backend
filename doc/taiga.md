# Taiga Git Automation & CLI Setup

This repository includes a custom, zero-dependency integration with Taiga. It allows you to automatically update task statuses via Git commit messages, or manage tasks directly from your terminal.

## 1. Initial Setup (Run Once)

When you clone this repository, Git hooks are disabled by default. Follow these steps to activate the Taiga automation on your local machine:

**1. Activate the custom Git hooks:**
Run this command in your terminal at the root of the project:
```bash
git config core.hooksPath .githooks
```
## 2. Set up your credentials:
Copy the provided example environment file to create your own local .env file:
```bash
cp .env.example .env
```
(Inside *.env*, you must set *TAIGA_USERNAME* and *TAIGA_PASSWORD*)

## 3. Usable Functions
Once initialized, you have three built-in ways to interact with Taiga.

### Function 1: Automated Git Commits
Update tasks automatically when committing code by adding TG-{ID} #{status_slug} anywhere in your commit message.
```bash
git commit -m "Fix login layout TG-145 #in-progress"
```
### Function 2: List Active Tasks
View all tasks in your current active sprint directly in the terminal.
```bash
# Windows
.\taiga tasks

# Mac/Linux
./taiga tasks
```
View all tasks assigned to you or left unassigned.
```bash
# Assigned to you
.\taiga tasks m

# Left Unasigned
.\taiga tasks u
```

### Function 3: Manual Task Update
Change a task's status from the terminal without making a code commit.
```bash
# Windows
.\taiga update 145 closed

# Mac/Linux
./taiga update 145 closed
```
When updating a task unassigned, it is automatically assigned to the user.

### Function 4: Manual Task Assign
Change a task's assignment from terminal.
```bash
# Windows
.\taiga assign 145

# Mac/Linux
./taiga assign 145
```