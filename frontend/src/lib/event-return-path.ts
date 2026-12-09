export function eventPaymentPath(eventId: number): string {
  return `/events/${eventId}?payment=1`;
}

export function safeEventReturnPath(requested: string | null): string {
  return requested && /^\/events\/\d+(?:\?payment=1)?$/.test(requested)
    ? requested : "/account";
}
