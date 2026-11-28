---
id: troubleshooting
title: Troubleshooting
description: Troubleshooting · CyTools_ImageStudio
section: Guide
order: 30
previous: guide-lisez-moi
next:
parent: overview
revision: 78b8932fc35568c3
---

## Installed weights do not appear {#first-check}

Confirm which server will run the job. Local managed engines read registered model folders, while external servers list their own weights. Refresh the catalogue and verify that the recipe can select all required components.

## Read the job details {#jobs}

Open the application log and read the first error for the failed job. Retry with a small local input. Verify that a new result appears and export the files you need.
