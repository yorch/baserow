/**
 * Compatibility shim. Baserow no longer has licenses: every feature is always
 * enabled, so these helpers are no-ops. They only exist so that specs that used to
 * activate an enterprise license keep compiling. TODO: drop the calls from the specs
 * and delete this file.
 */
import { User } from "./user";

export type License = {
    id?: number,
    license: string,
    alreadyExistedAtStart: boolean
}

const ENTERPRISE_LICENSE = "";

export { ENTERPRISE_LICENSE }

export async function createLicense(key: string, user?: User): Promise<License> {
    return { license: key, alreadyExistedAtStart: true }
}

export async function deleteLicense(license: License, user?: User): Promise<void> {
    // Nothing to clean up: there are no licenses anymore.
}
