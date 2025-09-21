#!/bin/sh
git diff --cached --name-only | while read file; do
  if [ ! -f " \\
