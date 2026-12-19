import test from 'node:test'
import assert from 'node:assert/strict'
import { previewJobs } from '../src/api/jobSample.js'

const observed_at = '2026-04-02T04:00:00Z'

function fixture() {
  return {
    items: [{
      id: 'linkedin:123', title: 'Test & Research', sample_id: 'fixture', observed_at,
      employer: 'Example', location: 'Boston', url: 'https://example.org/untrusted'
    }],
    sample_status: {
      id: 'fixture', product: 'linkedin-jobs', observed_at, item_count: 1,
      warnings: [], cap_reached: true, upgrade_url: 'https://example.org/other'
    }
  }
}

test('preview uses a fixed public destination and builds a bounded text source', async t => {
  const request = t.mock.method(globalThis, 'fetch', async () => Response.json(fixture()))
  const result = await previewJobs('C++ & data', 'Boston')
  assert.equal(request.mock.calls.length, 1)
  const [url, options] = request.mock.calls[0].arguments
  assert.equal(url, 'https://tools.tensorust.com/research-feeds/linkedin-jobs?keywords=C%2B%2B+%26+data&location=Boston&format=json&channel=mirofish')
  assert.equal(options.credentials, 'omit')
  assert.equal(options.redirect, 'error')
  assert.equal(options.referrerPolicy, 'no-referrer')
  assert.equal(result.capped, true)
  assert.equal(result.count, 1)
  assert.equal(new URL(result.report).origin, 'https://tools.tensorust.com')
  const source = JSON.parse(result.text)
  assert.equal(source.observed_at, observed_at)
  assert.equal(source.jobs[0].salary, null)
  assert.equal(source.jobs[0].url, 'https://www.linkedin.com/jobs/view/123/')
  assert.ok(!result.text.includes('example.org'))
})

test('invalid fields never leave the browser', async t => {
  const request = t.mock.method(globalThis, 'fetch', async () => Response.json(fixture()))
  await assert.rejects(previewJobs('  ', 'Boston'))
  await assert.rejects(previewJobs('data', 'x'.repeat(101)))
  assert.equal(request.mock.calls.length, 0)
})

test('a successful empty sample is distinct from throttling or inconsistent data', async t => {
  const sample = fixture()
  let status = 200
  t.mock.method(globalThis, 'fetch', async () => Response.json(sample, { status }))
  sample.items[0].sample_id = 'different'
  await assert.rejects(previewJobs('data', 'Boston'))
  sample.items = []
  sample.sample_status.item_count = 0
  assert.equal((await previewJobs('data', 'Boston')).count, 0)
  status = 429
  await assert.rejects(previewJobs('data', 'Boston'))
})
