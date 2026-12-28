# Reporting a security problem

Oasis Agritech instruments run offline on farms, but they still run software (Raspberry Pi, ESP32 and Arduino code, small web pages and data-export tools). If you find a fault that could let someone read or change a farm's data, take over a device, or make an instrument give unsafe readings, please tell us privately first.

## How to report

- Email **info@oasisagritech.org** with the subject line "Security".
- Say which repository and version or commit, what you found, and how to reproduce it.
- Please do not open a public GitHub issue for a security problem until it is fixed.

The same contact is published at https://oasisagritech.org/.well-known/security.txt.

## What happens next

- We will confirm that we have the report.
- We will tell you whether we can reproduce it and what we plan to do.
- When a fix is published, we will credit you in the release notes unless you ask us not to.

## Scope

Every instrument is a research prototype and none has finished a field trial. A wrong reading that is not caused by a security fault is a normal bug: please open an ordinary issue for it.

## Supported versions

Only the latest commit on the `main` branch of each repository is supported. Older releases and Zenodo archive copies are not patched.
