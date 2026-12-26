-- The ordinary shares of every company that has or had the name of a peer an offer document names.
-- The market's tables are read and not its models, whose views a sync drops while it rebuilds them.
with listed as (
    select
        names.isin,
        names.name
    from (
        select
            isin,
            name
        from {{ source('market', 'instrument_name') }}
        where as_of_date <= '{{ var("as_of_date", "9999-12-31") }}'
        union all
        select
            isin,
            name
        from {{ source('market', 'instrument_master') }}
    ) as names
    -- The eighth and ninth characters of an ISIN tell a company's ordinary shares from its other
    -- securities.
    where names.isin like 'INE____01%'
),

-- A name without its legal form, its punctuation and the words the lists leave out or add.
spelled as (
    select
        isin,
        name,
        replace(
            regexp_replace(
                regexp_replace(
                    lower(replace(regexp_replace(name, '-\$$', ''), '&', ' and ')),
                    '[^a-z0-9 ]', ' ', 'g'
                ),
                '\m(limited|ltd|company|co|the|india)\M', '', 'g'
            ),
            ' ', ''
        ) as spelling
    from (
        select
            isin,
            name
        from listed
        union all
        select distinct
            null as isin,
            item as name
        from {{ ref('stg_ipo_document_facts') }}
        where field like 'peer\_%'
    ) as every_name
)

select distinct
    peers.name as company_name,
    companies.isin
from spelled as peers
inner join spelled as companies on peers.spelling = companies.spelling
where peers.isin is null and companies.isin is not null
