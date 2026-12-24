import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

const git = (cwd, ...args) => execFileSync('git', ['-C', cwd, ...args], { encoding: 'utf8', maxBuffer: 268435456 });
export const shortHash = (text) => createHash('sha1').update(text).digest('hex').slice(0, 12);

function stateOf(folder) {
    const changed = [...new Set(git(folder, 'ls-files', '-z', '-m', '-o', '--exclude-standard', '--', '.').split('\0').filter(Boolean))].sort();
    const contents = changed.map((f) => { const file = join(folder, f); return `${f} ${existsSync(file) ? shortHash(readFileSync(file)) : 'deleted'}`; });
    return [git(folder, 'ls-files', '-s', '--', '.'), ...contents].join('\n');
}

export const codeSignature = (folders) => shortHash(folders.map(stateOf).join('\n'));
export const filesSignature = (files) => shortHash(files.map((f) => readFileSync(f, 'utf8')).join('\n'));
