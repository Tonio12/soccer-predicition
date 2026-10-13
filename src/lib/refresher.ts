/** Single-flight refresh runner, kept free of React so it can be tested directly. */
export function createRefresher(
  refetch: () => Promise<unknown> | unknown,
  hooks: {
    onStart: () => void;
    onEnd: () => void;
    onError: (error: unknown) => void;
  },
): () => Promise<void> {
  let inFlight = false;
  return async () => {
    if (inFlight) return;
    inFlight = true;
    hooks.onStart();
    try {
      await refetch();
    } catch (error) {
      hooks.onError(error);
    } finally {
      inFlight = false;
      hooks.onEnd();
    }
  };
}
