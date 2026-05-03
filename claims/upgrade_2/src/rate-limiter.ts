import Bottleneck from "bottleneck";

export function createLimiter(requestsPerMinute: number): Bottleneck {
  return new Bottleneck({
    minTime: 60000 / requestsPerMinute,
    maxConcurrent: 1,
  });
}
