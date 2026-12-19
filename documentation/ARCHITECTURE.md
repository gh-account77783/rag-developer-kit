# How the kit works

## System

```{mermaid}
flowchart LR
    Browser --> Gateway
    App --> Gateway
    MCP --> Gateway
    Gateway --> Reader
    Gateway --> Keycloak
    Reader --> Keycloak
    Keycloak --> PostgreSQL
    Reader --> Redis
    Reader --> Stores[SQLite, files, Chroma and Neo4j]
    Worker --> Stores
    Reader --> Models
    Worker --> Models
```

The browser, REST API and MCP use one reader service. Keycloak is the identity
authority. Redis can share request counts and remembered answers. Model calls
can stay local or go to configured providers. The Docker gateway exposes the
reader and sign-in routes while keeping storage private.

## A question

```{mermaid}
flowchart TD
    Q[Question and caller] --> A[Resolve allowed collections]
    A --> R[Retrieve passages from active versions]
    R --> E{Enough evidence?}
    E -->|No| N[Report insufficient evidence]
    E -->|Yes| S[Compose sentences with citations]
    S --> C[Check support when enabled]
    C --> V[Recheck access and versions]
    N --> V
    V --> D[Deliver or withhold]
```

Graph search combines lexical and vector evidence and can follow related facts.
A citation ties the excerpt to a document ID, version ID and locator such as
a PDF page. Search returns ranked passages without generating an answer.
Verification checks a supplied draft against supplied sources.

## An upload

```{mermaid}
flowchart LR
    U[Bounded upload] --> J[Durable job]
    J --> P[Parse in a worker]
    P --> B[Build a new version and indexes]
    B --> T{Ready to publish?}
    T -->|Yes| A[Switch active version]
    T -->|No| K[Keep prior version]
    A --> F[Read optional facts]
```

SQLite tracks document identity, jobs and publication. Files preserve originals.
Chroma stores embeddings and Neo4j stores graph data. The worker builds derived
data before switching visibility. Separate physical versions protect the last
good publication when a replacement fails.

## Sign-in and isolation

```{mermaid}
sequenceDiagram
    participant C as Browser or client
    participant K as Keycloak
    participant R as Reader
    participant S as Library
    C->>K: Sign in or request app grant
    K-->>C: Authorization result
    C->>R: Session or bearer token
    R->>K: Check active grant
    R->>S: Read within current collection rights
    S-->>R: Versioned evidence
    R->>K: Recheck access
    R-->>C: Authorized result
```

Browser sessions use CSRF protection for writes. Apps own collections. People
read shared files and administrators can read across collections. An MCP client
inherits the signed-in identity's rights. An opaque ID alone grants nothing.

## Connected facts

```{mermaid}
flowchart LR
    A[Schedule, page 2] --> X[Boat A]
    X -->|departs from| P[North Pier]
    B[Access guide, page 4] --> P
    P -->|opens at| H[06:30]
    P --> R[Candidate passages]
    R --> V[Check source versions and access]
```

A connection can lead from one document to another. Facts and explicit links
guide retrieval. Readers still need the original passages to judge a claim.
Optional extraction runs after upload and can lag behind ordinary search.
See [graph switches](operations.md) to control extraction and use.

## Code map

The import package lives in `src/rag_developer_kit`. Start with `product_server.py`
for browser and MCP, `api.py` for REST, `access.py` for collections and `reader.py`
for the shared retrieval boundary. `jobs.py` and `ingestion.py` coordinate work,
`metadata.py` records state, and `rag/graph` contains graph search.
The frontend sources live in `frontend` and the packaged build lives in `assets/web`.
