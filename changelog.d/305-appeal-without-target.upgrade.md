Going back to the version before, once an appeal has been saved without a target, takes one more
command, or that appeal's pages and every page with its card stop working. After checking out the
previous tag and building it, and before `up -d`, run
`sudo docker compose exec web python manage.py migrate campaigns 0018`: empty targets become 0, and
nothing else changes. Between that and `up -d`, an appeal can't be saved without a target
([#305](https://github.com/dipbazz/trayi/issues/305)).
