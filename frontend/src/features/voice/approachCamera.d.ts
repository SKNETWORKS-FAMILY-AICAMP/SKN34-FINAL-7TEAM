export function observeApproach(callbacks: {
  onApproach: () => void; onDeparture: () => void; onUnavailable: () => void;
}): () => void;
