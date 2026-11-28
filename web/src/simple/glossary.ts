/**
 * Plain-English glossary for the Simple view. Every human-facing word for a service, a metric,
 * a status or a technical term comes from here, so the wording stays consistent and is easy to fix.
 */

const SERVICE_NAMES: Record<string, string> = {
  // Online Boutique
  frontend: 'website', 'frontend-external': 'website entrance', cartservice: 'shopping cart',
  productcatalogservice: 'product catalog', currencyservice: 'currency converter', paymentservice: 'payments',
  shippingservice: 'shipping', emailservice: 'email sender', checkoutservice: 'checkout',
  recommendationservice: 'recommendations', adservice: 'ads', redis: 'shopping cart storage',
  // Sock Shop
  'front-end': 'website', carts: 'shopping cart', 'carts-db': 'shopping cart database', catalogue: 'product catalogue',
  'catalogue-db': 'catalogue database', orders: 'orders', 'orders-db': 'orders database', payment: 'payments',
  shipping: 'shipping', user: 'user accounts', 'user-db': 'user accounts database', 'queue-master': 'order queue worker',
  rabbitmq: 'message queue', 'rabbitmq-exporter': 'message queue monitor', 'session-db': 'login sessions database',
  // Train Ticket
  'ts-ui-dashboard': 'website', 'ts-auth-service': 'login & security', 'ts-user-service': 'user accounts',
  'ts-verification-code-service': 'login codes', 'ts-order-service': 'ticket orders',
  'ts-order-other-service': 'ticket orders (regional trains)', 'ts-route-service': 'train routes',
  'ts-route-plan-service': 'route planner', 'ts-train-service': 'train list', 'ts-travel-service': 'trip search',
  'ts-travel2-service': 'trip search (regional trains)', 'ts-travel-plan-service': 'trip planner',
  'ts-seat-service': 'seat booking', 'ts-station-service': 'stations', 'ts-basic-service': 'basic trip info',
  'ts-ticketinfo-service': 'ticket info', 'ts-price-service': 'ticket prices', 'ts-config-service': 'settings',
  'ts-preserve-service': 'reservations', 'ts-preserve-other-service': 'reservations (regional trains)',
  'ts-food-service': 'meal orders', 'ts-food-map-service': 'meal menus', 'ts-payment-service': 'payments',
  'ts-inside-payment-service': 'in-app wallet', 'ts-cancel-service': 'cancellations', 'ts-rebook-service': 'rebooking',
  'ts-execute-service': 'ticket check-in', 'ts-security-service': 'fraud checks', 'ts-contacts-service': 'passenger contacts',
  'ts-assurance-service': 'travel insurance', 'ts-consign-service': 'luggage', 'ts-consign-price-service': 'luggage prices',
  'ts-notification-service': 'notifications', 'ts-news-service': 'news', 'ts-voucher-service': 'vouchers',
  'ts-avatar-service': 'profile pictures', 'ts-ticket-office-service': 'ticket offices',
}

/** "carts-db" -> "shopping cart database"; falls back to a cleaned-up version of the raw name. */
export function plainName(service: string): string {
  if (SERVICE_NAMES[service]) return SERVICE_NAMES[service]
  const ts = service.match(/^ts-(.+?)-(mongo|mysql)$/)
  if (ts) return `${(SERVICE_NAMES[`ts-${ts[1]}-service`] ?? ts[1].replace(/-/g, ' '))} database`
  const admin = service.match(/^ts-admin-(.+)-service$/)
  if (admin) return `admin: ${admin[1].replace(/-/g, ' ')}`
  return service
}

/** "user (user accounts)" — the technical name stays visible, the nickname explains it. */
export function labelled(service: string): string {
  const p = plainName(service)
  return p === service ? service : `${service} (${p})`
}

export const METRIC_WORDS: Record<string, string> = {
  cpu: 'CPU load', mem: 'memory use', diskio: 'disk activity', socket: 'open connections',
  'latency-50': 'response time', 'latency-90': 'slowest response times', error: 'error rate', workload: 'traffic',
}
export const metricWord = (m: string | undefined) => (m ? METRIC_WORDS[m] ?? m : 'activity')

/** 0.31 -> "1.3×"; 11.6 -> "about 12×"; huge values are capped so nothing looks like a typo. */
export function times(x: number): string {
  if (!Number.isFinite(x) || x <= 0) return 'barely'
  if (x >= 1000) return 'over 1,000×'
  if (x >= 10) return `about ${Math.round(x)}×`
  if (x >= 2) return `about ${x.toFixed(0)}×`
  return `${x.toFixed(1)}×`
}

export type Confidence = { word: 'High' | 'Medium' | 'Low'; tone: 'good' | 'mid' | 'low' }
export function confidenceWord(c: number): Confidence {
  if (c >= 0.8) return { word: 'High', tone: 'good' }
  if (c >= 0.6) return { word: 'Medium', tone: 'mid' }
  return { word: 'Low', tone: 'low' }
}

export const STATUS = { root: '✓ Root cause', rejected: '✗ Not the cause' }

/** One-sentence explanations behind the "?" badges. */
export const HELP: Record<string, string> = {
  rootCause: 'The service where the problem started — fixing it fixes the others.',
  confidence: 'How clearly the evidence separates this service from the next suspect. It is computed by a fixed formula, not guessed.',
  unusual: 'How far a service moved away from its own normal behaviour before the incident — not how busy it is.',
  firstWrong: 'Which services started to misbehave earliest after the incident began.',
  obvious: 'The service a quick look at a dashboard would blame: the one using the most CPU.',
  normalLevel: 'The typical value of this measurement in the 12 minutes before the incident.',
  callMap: 'A map of which service calls which, built from request traces.',
  incidentStart: 'The moment the problem was injected into the system (known in this benchmark).',
}
