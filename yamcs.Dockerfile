# Yamcs, run as the official yamcs/quickstart project runs it: `mvn yamcs:run` on Java 21.
# Pinned; bump on purpose, never to a release younger than five days.
FROM maven:3.9.16-eclipse-temurin-21

# The archive and Maven's download cache are volumes; they take these directories' owner (uid 1000)
# when created, so Yamcs runs as your user.
RUN mkdir -p /var/lib/yamcs /var/cache/maven && chown 1000:1000 /var/lib/yamcs /var/cache/maven

# The image's entrypoint copies settings into $MAVEN_CONFIG, /root/.m2 by default, which uid 1000 can't write.
ENV HOME=/tmp \
    MAVEN_CONFIG=/tmp/.m2
WORKDIR /yamcs
