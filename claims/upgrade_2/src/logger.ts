import pino from "pino";

export const logger = pino({
  transport: {
    targets: [
      {
        target: "pino/file",
        level: "info",
        options: { destination: "logs/audit.log", mkdir: true },
      },
      {
        target: "pino-pretty",
        level: "info",
        options: { colorize: true },
      },
    ],
  },
});

export const consoleLogger = pino({
  transport: {
    target: "pino-pretty",
    options: { colorize: true },
  },
});
