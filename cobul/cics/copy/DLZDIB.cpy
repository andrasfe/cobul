      * The DL/I interface block, for programs with EXEC DLI.
      * cicspp.py puts it in their WORKING-STORAGE, as the translator
      * does; see cobul/cics/execdli.py.
       01  DLZDIB.
           05  DIBVER        PIC X(2) VALUE SPACES.
           05  DIBSTAT       PIC X(2) VALUE SPACES.
           05  DIBSEGM       PIC X(8) VALUE SPACES.
           05  DIBFIL01      PIC X VALUE SPACE.
           05  DIBFIL02      PIC X VALUE SPACE.
           05  DIBSEGLV      PIC X(2) VALUE SPACES.
           05  DIBKFBL       PIC S9(4) COMP VALUE 0.
           05  DIBDBDNM      PIC X(8) VALUE SPACES.
           05  DIBDBORG      PIC X(8) VALUE SPACES.
           05  DIBFIL03      PIC X(6) VALUE SPACES.
