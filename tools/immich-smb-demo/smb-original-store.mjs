import { spawn } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { Transform } from 'node:stream';
import { pipeline } from 'node:stream/promises';

function start(python, helper, configuration, args, { signal, stdin, stdout }) {
  const process = spawn(python, [helper, '--config-file', configuration, ...args], {
    shell: false,
    stdio: [stdin, stdout, 'ignore'],
    signal,
  });
  const done = new Promise((resolve, reject) => {
    process.once('error', reject);
    process.once('close', (code, signal) => {
      if (code === 0) resolve();
      else reject(new Error('SMB helper failed: ' + (signal ?? code)));
    });
  });
  return { process, done };
}

export class SmbOriginalStore {
  constructor({ python = 'python3', helper, configuration }) {
    this.python = python;
    this.helper = helper;
    this.configuration = configuration;
  }

  async upload(name, source, size, { signal } = {}) {
    if (!Number.isSafeInteger(size) || size < 1) {
      throw new RangeError('Upload needs a positive integer size');
    }
    const { process, done } = start(
      this.python,
      this.helper,
      this.configuration,
      ['put', name, '--size', String(size)],
      { signal, stdin: 'pipe', stdout: 'ignore' },
    );
    try {
      await Promise.all([pipeline(source, process.stdin, { signal }), done]);
    } catch (error) {
      process.kill();
      await done.catch(() => {});
      throw error;
    }
  }

  async uploadMultipart(name, source, { signal } = {}) {
    const token = randomUUID().replaceAll('-', '');
    const args = ['--token', token];
    const { process, done } = start(this.python, this.helper, this.configuration, ['stage', name, ...args], {
      signal,
      stdin: 'pipe',
      stdout: 'ignore',
    });
    let size = 0;
    const counter = new Transform({
      transform(chunk, _encoding, callback) {
        size += chunk.length;
        callback(null, chunk);
      },
    });
    try {
      await Promise.all([pipeline(source, counter, process.stdin, { signal }), done]);
      signal?.throwIfAborted();
      await start(this.python, this.helper, this.configuration, ['commit', name, ...args, '--size', String(size)], {
        signal,
        stdin: 'ignore',
        stdout: 'ignore',
      }).done;
    } catch (error) {
      process.kill();
      await done.catch(() => {});
      await start(this.python, this.helper, this.configuration, ['discard', name, ...args], {
        signal: AbortSignal.timeout(10_000),
        stdin: 'ignore',
        stdout: 'ignore',
      }).done.catch(() => {});
      throw error;
    }
  }

  async download(name, destination, { signal } = {}) {
    const { process, done } = start(this.python, this.helper, this.configuration, ['get', name], {
      signal,
      stdin: 'ignore',
      stdout: 'pipe',
    });
    try {
      // Keep the destination open until SMB completes successfully. A helper
      // error after sending part of the file must still fail the download.
      await Promise.all([pipeline(process.stdout, destination, { signal, end: false }), done]);
      await new Promise((resolve, reject) => {
        destination.once('error', reject);
        destination.end(resolve);
      });
    } catch (error) {
      process.kill();
      destination.destroy();
      await done.catch(() => {});
      throw error;
    }
  }

  async size(name, { signal = AbortSignal.timeout(12_000) } = {}) {
    const { process, done } = start(this.python, this.helper, this.configuration, ['stat', name], {
      signal,
      stdin: 'ignore',
      stdout: 'pipe',
    });
    const output = (async () => {
      let result = '';
      for await (const chunk of process.stdout) {
        result += chunk.toString();
        if (result.length > 32) {
          process.kill();
          throw new Error('Invalid SMB file size response');
        }
      }
      return result.trim();
    })();
    const [, result] = await Promise.all([done, output]);
    const size = Number(result);
    if (!/^\d+$/.test(result) || !Number.isSafeInteger(size) || size <= 0) {
      throw new Error('Invalid SMB file size');
    }
    return size;
  }

  async delete(name, { signal = AbortSignal.timeout(12_000) } = {}) {
    await start(this.python, this.helper, this.configuration, ['delete', name], {
      signal,
      stdin: 'ignore',
      stdout: 'ignore',
    }).done;
  }
}
