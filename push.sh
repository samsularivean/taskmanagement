#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
git init
git add .
git commit -m "Initial commit: Task Management app" || true
git remote remove origin 2>/dev/null || true
git remote add origin https://github.com/samsularivean/taskmanagement.git
git branch -M main
git push -u origin main
