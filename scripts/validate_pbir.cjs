// Validate every PBIR/PBIP JSON file in pbi/ against Microsoft's published schemas (draft-07).
// Usage: node scripts/validate_pbir.cjs <schema-root>
//   <schema-root> holds the schemas laid out as in github.com/microsoft/json-schemas (fabric/...).
// Needs the `ajv` package (v6) resolvable through NODE_PATH.
const fs = require('fs')
const path = require('path')
const Ajv = require('ajv')

const schemaRoot = process.argv[2]
const BASE = 'https://developer.microsoft.com/json-schemas/'
const ajv = new Ajv({ allErrors: true, schemaId: 'auto', jsonPointers: true, unknownFormats: 'ignore' })
ajv.addMetaSchema(require('ajv/lib/refs/json-schema-draft-06.json'))

const walk = (dir) => fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
  e.isDirectory() ? walk(path.join(dir, e.name)) : [path.join(dir, e.name)])

for (const file of walk(schemaRoot).filter((f) => f.endsWith('.json'))) {
  const url = BASE + path.relative(schemaRoot, file).split(path.sep).join('/')
  const schema = JSON.parse(fs.readFileSync(file, 'utf8'))
  delete schema.id
  schema.$id = url
  ajv.addSchema(schema)
}

const root = path.join(__dirname, '..', 'pbi')
let checked = 0
let failed = 0
for (const file of walk(root).filter((f) => /\.(json|pbir|pbism|pbip)$/.test(f) && !f.includes(`${path.sep}.pbi${path.sep}`) && !f.includes(`${path.sep}_old${path.sep}`))) {
  const doc = JSON.parse(fs.readFileSync(file, 'utf8'))
  if (!doc.$schema) continue
  const validate = ajv.getSchema(doc.$schema)
  if (!validate) {
    console.log(`NO SCHEMA  ${path.relative(root, file)}  (${doc.$schema})`)
    failed++
    continue
  }
  checked++
  if (!validate(doc)) {
    failed++
    console.log(`INVALID    ${path.relative(root, file)}`)
    for (const e of validate.errors.slice(0, 8)) console.log(`   ${e.dataPath || '/'} ${e.message} ${JSON.stringify(e.params)}`)
  }
}
console.log(`${checked} files checked against their schema, ${failed} problems`)
process.exit(failed ? 1 : 0)
