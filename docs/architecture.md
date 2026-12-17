# Architecture

> Owner: Backend (everyone adds their section). Keep it short and accurate.

## Overview
TBD: one paragraph and a simple diagram of the services (web, worker, db, mailpit).

## Multi-tenancy and roles
TBD: how every record belongs to an organization, how queries are scoped, why another organization's record returns "not found", the five roles and their permissions.

## Project types (configuration)
TBD: how project types set labels, rating scales, testing rounds and custom fields, and where each screen, export and AI prompt reads them.

## Audit flow
TBD: Project -> Objectives -> Risks and Controls -> Control Tests on samples with evidence -> Issues -> Actions -> Report.

## Background jobs
TBD: django-q2, what runs in the worker, how AI calls are queued and retried.

## AI layer
TBD: how an AI draft is created, shown, accepted or edited, and logged (AI run log). Link to the pages in `docs/ai/`.

## Data and seeding
TBD: how `seed_demo --seed 42` builds Kestrel Supply Co. and the second organization, and where the planted problems and answer keys live.
