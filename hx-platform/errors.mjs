// Only explicitly classified, operator-facing errors cross the HTTP boundary.
export class PublicError extends Error {}
export const publicError=(error,fallback)=>error instanceof PublicError?error.message.slice(0,500):fallback;
