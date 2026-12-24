import { execFile } from 'node:child_process';
import { promisify } from 'node:util';

const exec = promisify(execFile);
const NEXT = '@@next@@';

const DRIVERS = {
    sqlserver: {
        separator: '~',
        shell: ({ database, user = 'sa', passwordEnv = 'MSSQL_SA_PASSWORD' }) => `/opt/mssql-tools18/bin/sqlcmd -b -C -S localhost -U ${user} -P "$${passwordEnv}" -d ${database} -f 65001 -h -1 -W -w 8000 -s "~" -Q "$0"`,
        wrap: (sql) => `SET NOCOUNT ON; ${sql}`,
        text: (column) => `COALESCE(CONVERT(nvarchar(300),${column},121),'NULL')`,
        columns: (table) => `SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME='${table}'`,
        tables: "SELECT name FROM sys.tables ORDER BY name",
        checksum: (table) => `SELECT '${table}', COUNT_BIG(*), CHECKSUM_AGG(BINARY_CHECKSUM(*)) FROM ${table}`,
        hold: (sql, seconds) => `BEGIN TRAN; ${sql}; WAITFOR DELAY '00:00:0${seconds}'; COMMIT`,
    },
    postgres: {
        separator: '\u0001',
        shell: ({ database, userEnv = 'POSTGRES_USER' }) => `psql -v ON_ERROR_STOP=1 -U "\${${userEnv}:-postgres}" -d ${database} -At -F "\u0001" -P footer=off -c "$0"`,
        wrap: (sql) => sql,
        text: (column) => `coalesce(${column.toLowerCase()}::text,'NULL')`,
        columns: (table) => `SELECT column_name FROM information_schema.columns WHERE table_name='${table.toLowerCase()}' AND table_schema=current_schema()`,
        tables: "SELECT table_name FROM information_schema.tables WHERE table_schema=current_schema() AND table_type='BASE TABLE' ORDER BY 1",
        checksum: (table) => `SELECT '${table}', count(*), coalesce(sum(hashtextextended(t::text,0)),0) FROM ${table} t`,
        hold: (sql, seconds) => `BEGIN; ${sql}; SELECT pg_sleep(${seconds}); COMMIT`,
    },
};

export async function assertLocalDocker() {
    const { stdout } = await exec('docker', ['context', 'inspect', '--format', '{{.Endpoints.docker.Host}}']);
    const host = process.env.DOCKER_HOST || stdout.trim();
    if (!/^(npipe|unix):/.test(host)) throw new Error(`Docker không phải local: ${host}`);
}

export function connect(target) {
    const driver = DRIVERS[target.kind];
    if (!driver) throw new Error(`không có driver ${target.kind}, chỉ có ${Object.keys(DRIVERS)}`);
    const query = async (sql) => {
        const { stdout } = await exec('docker', ['exec', target.container, 'sh', '-c', driver.shell(target), driver.wrap(sql)], { encoding: 'utf8', maxBuffer: 268435456 });
        return stdout.split(/\r?\n/).filter(Boolean).map((l) => l.split(driver.separator));
    };
    const queryAll = async (sqls) => {
        const parts = [[]];
        for (const row of await query(sqls.join(`; SELECT '${NEXT}'; `))) {
            if (row[0] === NEXT) parts.push([]);
            else parts.at(-1).push(row);
        }
        if (parts.length !== sqls.length) throw new Error(`${target.container}: ${parts.length} kết quả cho ${sqls.length} câu`);
        return parts;
    };
    return { ...driver, query, queryAll };
}
