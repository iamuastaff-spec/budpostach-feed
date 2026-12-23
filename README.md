# Budpostach → Prom.ua feed

This repository builds a separate XML feed using the authenticated Budpostach catalog endpoint.

## Required secret

In **Settings → Secrets and variables → Actions → New repository secret**, add:

- Name: `BUDPOSTACH_CATALOG_URL`
- Value: the full HTTPS catalog request URL copied from the Budpostach browser Network request. Keep the key private; never commit it to this repository.

## Run

Open **Actions → Refresh Budpostach Prom feed → Run workflow**. The scheduled workflow then refreshes every four hours (GitHub schedule uses UTC and may start a little later under load).

The published file will be `public/budpostach.xml`. Enable GitHub Pages with **Deploy from a branch → main → /public** to publish it at:

`https://iamuastaff-spec.github.io/budpostach-feed/budpostach.xml`

## Important catalog mapping

The builder deliberately expects Prom category mappings and commission percentages on each catalog product as `prom_category_id`, `prom_category_name`, and `commission_percent`. Those values must be populated using the reviewed mapping/commission table before enabling imports. Items without a category mapping or photo code are omitted. Only positive stock in Lubny is included. If the API returns an error or zero eligible products, the existing published feed is left untouched.
