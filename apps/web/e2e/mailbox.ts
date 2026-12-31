import { simpleParser } from "mailparser";
import { SMTPServer } from "smtp-server";

export const SMTP_PORT = 2526;

/** A real SMTP server, so the test covers the queue, the worker and delivery. */
export class Mailbox {
  private readonly messages: { to: string; text: string }[] = [];
  private readonly server = new SMTPServer({
    authOptional: true,
    disabledCommands: ["STARTTLS"],
    onData: (stream, session, done) => {
      simpleParser(stream).then((mail) => {
        for (const { address } of session.envelope.rcptTo) {
          this.messages.push({ to: address, text: mail.text ?? "" });
        }
        done();
      }, done);
    },
  });

  open() {
    return new Promise<void>((resolve) => this.server.listen(SMTP_PORT, "127.0.0.1", resolve));
  }

  close() {
    return new Promise<void>((resolve) => this.server.close(resolve));
  }

  /** Waits for the next message to this address and returns the link in it. */
  async link(to: string) {
    for (let attempt = 0; attempt < 100; attempt++) {
      const index = this.messages.findIndex((message) => message.to === to);
      const link = this.messages.splice(index, index < 0 ? 0 : 1)[0]?.text.match(/https?:\/\/\S+/)?.[0];
      if (link) return link;
      await new Promise((resolve) => setTimeout(resolve, 100));
    }
    throw new Error(`No mail arrived for ${to}`);
  }
}
