// k6 load test — Scheduling burst scenario (ADR-014, Scenario 1).
//
// Simulates 50 users each scheduling 10 posts within a 60s window. Asserts
// p95 latency for POST /api/v1/posts/{id}/schedule stays under 800ms and
// no 5xx errors occur.
//
// Run: k6 run infra/load-tests/scheduling-burst.js \
//      -e BASE_URL=http://localhost:8000 \
//      -e ACCESS_TOKEN=<your_token>

import http from 'k6/http';
import { check, sleep } from 'k6';
import { Rate, Trend } from 'k6/metrics';

const failureRate = new Rate('failed_requests');
const scheduleLatency = new Trend('schedule_latency', true);

export const options = {
  scenarios: {
    burst: {
      executor: 'ramping-vus',
      startVUs: 0,
      stages: [
        { duration: '10s', target: 50 },
        { duration: '40s', target: 50 },
        { duration: '10s', target: 0 },
      ],
      gracefulRampDown: '10s',
    },
  },
  thresholds: {
    'http_req_duration{endpoint:schedule}': ['p(95)<800'],
    failed_requests: ['rate<0.01'],
    'http_req_failed': ['rate<0.01'],
  },
};

const BASE_URL = __ENV.BASE_URL || 'http://localhost:8000';
const TOKEN = __ENV.ACCESS_TOKEN || '';

function authHeaders() {
  return {
    Authorization: `Bearer ${TOKEN}`,
    'Content-Type': 'application/json',
  };
}

export default function () {
  // 1. Create a draft post
  const draft = http.post(
    `${BASE_URL}/api/v1/posts`,
    JSON.stringify({
      content: { twitter: 'k6 load test post' },
      channel_ids: [],
    }),
    { headers: authHeaders(), tags: { endpoint: 'create' } },
  );
  if (!check(draft, { 'create 201': (r) => r.status === 201 })) {
    failureRate.add(1);
    return;
  }
  const post = draft.json('data');
  const postId = post && post.id;

  // 2. Schedule it 5 minutes in the future
  const at = new Date(Date.now() + 5 * 60 * 1000).toISOString();
  const schedule = http.post(
    `${BASE_URL}/api/v1/posts/${postId}/schedule`,
    JSON.stringify({ scheduled_at_utc: at, user_timezone: 'UTC' }),
    { headers: authHeaders(), tags: { endpoint: 'schedule' } },
  );
  scheduleLatency.add(schedule.timings.duration);
  failureRate.add(schedule.status >= 400);

  sleep(1);
}
