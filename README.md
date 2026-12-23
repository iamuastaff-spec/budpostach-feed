# Budpostach → Prom.ua XML feed

A separate, automatically refreshed Prom XML feed for products with positive stock in **Лубни**.

## One-time setup

1. In **Settings → Secrets and variables → Actions**, create a repository secret:
   - Name: `BUDPOSTACH_CATALOG_URL`
   - Value: the full HTTPS catalog request URL copied from Budpostach browser Network activity. It includes the supplier access key. Keep it private; do not commit it or send it in chat.
2. In **Settings → Pages**, choose **Deploy from a branch**, branch `main`, folder `/docs`, then save.
3. In **Actions → Refresh Budpostach Prom XML**, choose **Run workflow** for the first build.

The stable feed URL will be:

`https://iamuastaff-spec.github.io/budpostach-feed/budpostach.xml`

## Feed rules

- Includes only products whose Lubny stock is greater than zero.
- Products with no photo code or no approved Prom category mapping are omitted.
- Uses the reviewed product-to-Prom-category and single-commission mapping in `product_mapping_data.gz.b64`.
- Recalculates price from the current supplier cost, with a 46% net markup after Prom's single commission.
- Preserves the previous XML if the API request fails or the result has no eligible products.
- GitHub Actions refreshes every four hours (UTC); scheduled starts can be delayed by GitHub load.

The feed is separate from the existing Prospera catalog. During Prom import, do not select an option that hides or deletes items absent from this feed.
