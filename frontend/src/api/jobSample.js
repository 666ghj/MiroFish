// Public preview only. Keep local files, simulation instructions and API credentials out of the request.
export async function previewJobs(keywords, location, signal) {
  const search = { keywords: keywords.trim(), location: location.trim() }
  if (Object.values(search).some(value => !value || value.length > 100)) {
    throw new Error('Invalid public search')
  }
  const params = new URLSearchParams({ ...search, format: 'json', channel: 'mirofish' })
  const response = await fetch('https://tools.tensorust.com/research-feeds/linkedin-jobs?' + params, {
    credentials: 'omit', redirect: 'error', referrerPolicy: 'no-referrer', signal
  })
  if (!response.ok) throw new Error('Public sample unavailable')
  const { items, sample_status: status } = await response.json()
  if (status?.product !== 'linkedin-jobs' || !Array.isArray(items) || items.length > 10 ||
      status.item_count !== items.length || typeof status.cap_reached !== 'boolean' ||
      !Number.isFinite(Date.parse(status.observed_at)) || typeof status.id !== 'string' ||
      !Array.isArray(status.warnings) || !status.warnings.every(value => typeof value === 'string')) {
    throw new Error('Invalid sample metadata')
  }

  const jobs = items.map(item => {
    if (item.sample_id !== status.id || item.observed_at !== status.observed_at ||
        !/^linkedin:\d+$/.test(item.id) || typeof item.title !== 'string' ||
        ![item.employer, item.location, item.salary, item.published_at].every(
          value => value == null || typeof value === 'string'
        )) {
      throw new Error('Invalid listing')
    }
    return {
      title: item.title, employer: item.employer, location: item.location,
      salary: item.salary ?? null, published_at: item.published_at ?? null,
      url: 'https://www.linkedin.com/jobs/view/' + item.id.slice('linkedin:'.length) + '/'
    }
  })
  const text = JSON.stringify({
    source: 'LinkedIn public job sample via Tensorust', search,
    observed_at: status.observed_at, cap_reached: status.cap_reached,
    warnings: status.warnings, jobs
  }, null, 2)
  return {
    text, count: jobs.length, capped: status.cap_reached,
    report: 'https://tools.tensorust.com/linkedin-jobs?channel=mirofish#' +
      new URLSearchParams({ ...search, intent: 'expand' })
  }
}
