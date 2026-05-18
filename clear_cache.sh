docker buildx prune -a

docker ps -aq -f status=exited | xargs docker rm && docker system prune